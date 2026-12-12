// ecsdd-app: ECS deep dive 워크샵 샘플 애플리케이션
//
// 표준 라이브러리만 사용 → 정적 바이너리 하나 → distroless/static 위에서 셸 없이 실행.
// 워크샵에서 관찰할 동작을 모두 이 바이너리 하나가 보여줍니다.
//
//	GET /              블루/그린 시각화 대시보드 (HTML)
//	GET /api/info      태스크 메타데이터(AZ, 태스크 ARN, 이미지 다이제스트, 버전, 색상)
//	GET /api/chain     api → backend(Service Connect) 호출 결과
//	GET /api/work?ms=N CPU 를 N ms 태워 스케일아웃 유발 (Lab 06)
//	GET /healthz       준비 상태. SIGTERM 수신 후에는 503 (드레이닝)
//	GET /livez         생존 상태
//	-healthcheck       컨테이너 헬스체크 모드 (셸/curl 없는 이미지용)
//
// 그레이스풀 셧다운 순서 (Lab 06 의 핵심):
//
//	SIGTERM → draining=true(/healthz 503) → PRE_STOP_DELAY 대기 → 새 연결 거부 + 진행 중 요청 완료 → 종료
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"html/template"
	"log/slog"
	"math"
	"math/rand/v2"
	"net"
	"net/http"
	"os"
	"os/signal"
	"runtime"
	"strconv"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
)

var version = "dev" // -ldflags "-X main.version=..." 로 주입

type taskMeta struct {
	TaskARN          string `json:"task_arn"`
	TaskID           string `json:"task_id"`
	AvailabilityZone string `json:"az"`
	LaunchType       string `json:"launch_type"`
	ImageDigest      string `json:"image_digest"`
	Image            string `json:"image"`
	Cluster          string `json:"cluster"`
	Family           string `json:"family"`
	Revision         string `json:"revision"`
}

type server struct {
	log       *slog.Logger
	meta      taskMeta
	draining  atomic.Bool
	inflight  atomic.Int64
	served    atomic.Int64
	failRate  float64
	color     string
	role      string
	upstream  string
	startedAt time.Time
	client    *http.Client
}

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

func main() {
	healthcheck := flag.Bool("healthcheck", false, "probe /livez on localhost and exit 0/1")
	flag.Parse()
	port := env("PORT", "8080")

	if *healthcheck {
		os.Exit(probe(port))
	}

	log := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	failRate, _ := strconv.ParseFloat(env("FAIL_RATE", "0"), 64)
	s := &server{
		log:       log,
		failRate:  failRate,
		color:     env("COLOR", "blue"),
		role:      env("ROLE", "api"),
		upstream:  os.Getenv("UPSTREAM_URL"),
		startedAt: time.Now(),
		client: &http.Client{
			Timeout: 5 * time.Second,
			Transport: &http.Transport{
				MaxIdleConns:        200,
				MaxIdleConnsPerHost: 100, // 기본값 2 는 서비스 간 호출이 많으면 TIME_WAIT 폭증의 원인
				IdleConnTimeout:     60 * time.Second,
			},
		},
	}
	s.meta = loadTaskMeta(log)

	mux := http.NewServeMux()
	mux.HandleFunc("GET /", s.dashboard)
	mux.HandleFunc("GET /api/info", s.info)
	mux.HandleFunc("GET /api/chain", s.chain)
	mux.HandleFunc("GET /api/work", s.work)
	mux.HandleFunc("GET /healthz", s.healthz)
	mux.HandleFunc("GET /livez", func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) })

	srv := &http.Server{
		Addr:              ":" + port,
		Handler:           s.middleware(mux),
		ReadHeaderTimeout: 5 * time.Second,
		// ALB idle timeout(60s) 보다 길게. 앱이 먼저 keep-alive 연결을 끊으면
		// ALB 가 막 닫힌 연결에 요청을 보내 502 가 납니다.
		IdleTimeout: 75 * time.Second,
	}

	ln, err := net.Listen("tcp", srv.Addr)
	if err != nil {
		log.Error("listen failed", "err", err)
		os.Exit(1)
	}
	log.Info("started", "version", version, "role", s.role, "color", s.color, "port", port,
		"gomaxprocs", runtime.GOMAXPROCS(0), "numcpu", runtime.NumCPU(), "task", s.meta.TaskID, "az", s.meta.AvailabilityZone)

	go func() {
		if err := srv.Serve(ln); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Error("serve failed", "err", err)
			os.Exit(1)
		}
	}()

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGTERM, syscall.SIGINT)
	got := <-sig

	// 1) 준비 상태를 내려 새 트래픽 유입을 멈춤 (Service Connect/ALB 헬스체크가 이를 감지)
	s.draining.Store(true)
	delay, _ := time.ParseDuration(env("PRE_STOP_DELAY", "5s"))
	log.Info("draining", "signal", got.String(), "pre_stop_delay", delay.String(), "inflight", s.inflight.Load())
	time.Sleep(delay)

	// 2) 진행 중인 요청을 마무리. stopTimeout(45s) 안에 끝나야 SIGKILL 을 피함
	timeout, _ := time.ParseDuration(env("SHUTDOWN_TIMEOUT", "30s"))
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil {
		log.Error("shutdown incomplete", "err", err, "inflight", s.inflight.Load())
	}
	log.Info("stopped", "served", s.served.Load(), "uptime_s", int(time.Since(s.startedAt).Seconds()))
}

func probe(port string) int {
	c := http.Client{Timeout: 2 * time.Second}
	r, err := c.Get("http://127.0.0.1:" + port + "/livez")
	if err != nil {
		return 1
	}
	defer r.Body.Close()
	if r.StatusCode != http.StatusOK {
		return 1
	}
	return 0
}

// ECS 태스크 메타데이터 엔드포인트 v4: 태스크 안에서만 접근 가능한 링크 로컬 주소.
// 자격 증명 엔드포인트(169.254.170.2)와는 다른 것입니다.
func loadTaskMeta(log *slog.Logger) taskMeta {
	m := taskMeta{TaskID: "local", AvailabilityZone: "local", LaunchType: "local"}
	base := os.Getenv("ECS_CONTAINER_METADATA_URI_V4")
	if base == "" {
		// EKS(쿠버네티스)에는 ECS 메타데이터 엔드포인트가 없다. 매니페스트가
		// Downward API 로 넣어 준 환경 변수(POD_NAME 등)를 대신 쓴다.
		// AZ 는 Downward API 로 바로 받을 수 없어서 NODE_ZONE 이 있을 때만 채운다.
		if pod := os.Getenv("POD_NAME"); pod != "" {
			m.TaskID, m.LaunchType = pod, "eks"
			m.TaskARN = os.Getenv("POD_NAMESPACE") + "/" + pod
			m.Cluster = os.Getenv("CLUSTER_NAME")
			m.Family = os.Getenv("POD_NAMESPACE")
			m.Image = os.Getenv("APP_IMAGE")
			if i := strings.LastIndex(m.Image, "@"); i >= 0 {
				m.ImageDigest = m.Image[i+1:]
			}
			if z := os.Getenv("NODE_ZONE"); z != "" {
				m.AvailabilityZone = z
			} else {
				m.AvailabilityZone = "node:" + os.Getenv("NODE_NAME")
			}
		}
		return m
	}
	c := http.Client{Timeout: 2 * time.Second}
	var task struct {
		TaskARN          string
		AvailabilityZone string
		LaunchType       string
		Cluster          string
		Family           string
		Revision         string
		Containers       []struct {
			Name       string
			Image      string
			ImageID    string
			DockerName string
		}
	}
	r, err := c.Get(base + "/task")
	if err != nil {
		log.Warn("task metadata unavailable", "err", err)
		return m
	}
	defer r.Body.Close()
	if err := json.NewDecoder(r.Body).Decode(&task); err != nil {
		log.Warn("task metadata decode failed", "err", err)
		return m
	}
	m.TaskARN, m.AvailabilityZone, m.LaunchType = task.TaskARN, task.AvailabilityZone, task.LaunchType
	m.Cluster, m.Family, m.Revision = task.Cluster, task.Family, task.Revision
	if i := strings.LastIndex(task.TaskARN, "/"); i >= 0 {
		m.TaskID = task.TaskARN[i+1:]
	}
	for _, ctr := range task.Containers {
		if ctr.Name == "app" {
			m.Image, m.ImageDigest = ctr.Image, ctr.ImageID
		}
	}
	return m
}

type statusRecorder struct {
	http.ResponseWriter
	status int
}

func (r *statusRecorder) WriteHeader(code int) { r.status = code; r.ResponseWriter.WriteHeader(code) }

// 접근 로그 = 애플리케이션 접속기록 (ISMS-P 2.9.4: 계정, 일시, 접속지, 수행업무)
func (s *server) middleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		s.inflight.Add(1)
		defer s.inflight.Add(-1)
		rec := &statusRecorder{ResponseWriter: w, status: 200}
		w.Header().Set("X-App-Version", version)
		w.Header().Set("X-App-Color", s.color)
		w.Header().Set("X-Task-Id", s.meta.TaskID)
		next.ServeHTTP(rec, r)
		s.served.Add(1)
		if r.URL.Path == "/healthz" || r.URL.Path == "/livez" {
			return
		}
		clientIP := r.Header.Get("X-Forwarded-For")
		if clientIP == "" {
			clientIP, _, _ = net.SplitHostPort(r.RemoteAddr)
		}
		user := r.Header.Get("X-User") // 실제 서비스에서는 인증 토큰의 subject
		if user == "" {
			user = "anonymous"
		}
		s.log.Info("access",
			"user", user, "client_ip", clientIP, "method", r.Method, "path", r.URL.Path,
			"status", rec.status, "duration_ms", float64(time.Since(start).Microseconds())/1000,
			"version", version, "color", s.color, "task_id", s.meta.TaskID, "az", s.meta.AvailabilityZone,
			"user_agent", r.UserAgent())
	})
}

func (s *server) healthz(w http.ResponseWriter, _ *http.Request) {
	if s.draining.Load() {
		http.Error(w, "draining", http.StatusServiceUnavailable)
		return
	}
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write([]byte("ok"))
}

func (s *server) maybeFail(w http.ResponseWriter) bool {
	if s.failRate > 0 && rand.Float64() < s.failRate {
		http.Error(w, `{"error":"injected failure (FAIL_RATE)"}`, http.StatusInternalServerError)
		return true
	}
	return false
}

func (s *server) infoMap() map[string]any {
	return map[string]any{
		"version": version, "color": s.color, "role": s.role,
		"task": s.meta, "uptime_s": int(time.Since(s.startedAt).Seconds()),
		"go": runtime.Version(), "arch": runtime.GOARCH, "gomaxprocs": runtime.GOMAXPROCS(0),
		"uid": os.Getuid(), "draining": s.draining.Load(), "inflight": s.inflight.Load(),
		"rootfs_writable": rootWritable(),
	}
}

// 루트 파일시스템이 정말 읽기 전용인지 앱 스스로 증명 (Lab 02 검증용)
func rootWritable() bool {
	f, err := os.CreateTemp("/", ".probe-")
	if err != nil {
		return false
	}
	name := f.Name()
	_ = f.Close()
	_ = os.Remove(name)
	return true
}

func writeJSON(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(v)
}

func (s *server) info(w http.ResponseWriter, _ *http.Request) {
	if s.maybeFail(w) {
		return
	}
	writeJSON(w, s.infoMap())
}

func (s *server) chain(w http.ResponseWriter, r *http.Request) {
	if s.maybeFail(w) {
		return
	}
	out := map[string]any{"version": version, "color": s.color, "task_id": s.meta.TaskID, "az": s.meta.AvailabilityZone}
	if s.upstream == "" {
		out["upstream"] = nil
		writeJSON(w, out)
		return
	}
	req, _ := http.NewRequestWithContext(r.Context(), http.MethodGet, s.upstream+"/api/info", nil)
	req.Header.Set("X-User", r.Header.Get("X-User"))
	start := time.Now()
	resp, err := s.client.Do(req)
	if err != nil {
		w.WriteHeader(http.StatusBadGateway)
		out["upstream_error"] = err.Error()
		writeJSON(w, out)
		return
	}
	defer resp.Body.Close()
	var up map[string]any
	_ = json.NewDecoder(resp.Body).Decode(&up)
	out["upstream"] = map[string]any{"status": resp.StatusCode, "latency_ms": time.Since(start).Milliseconds(), "body": up}
	if resp.StatusCode >= 500 {
		w.WriteHeader(http.StatusBadGateway)
	}
	writeJSON(w, out)
}

// CPU 를 실제로 태우는 엔드포인트. sleep 이 아니라 연산이어야 CPU 기반 스케일링이 반응합니다.
func (s *server) work(w http.ResponseWriter, r *http.Request) {
	if s.maybeFail(w) {
		return
	}
	ms, _ := strconv.Atoi(r.URL.Query().Get("ms"))
	if ms <= 0 {
		ms = 20
	}
	if ms > 2000 {
		ms = 2000
	}
	deadline := time.Now().Add(time.Duration(ms) * time.Millisecond)
	x := 0.0
	for i := 0; time.Now().Before(deadline); i++ {
		x += math.Sqrt(float64(i))
	}
	writeJSON(w, map[string]any{"burned_ms": ms, "task_id": s.meta.TaskID, "version": version, "color": s.color, "x": x > 0})
}

var dashTmpl = template.Must(template.New("d").Parse(dashboardHTML))

func (s *server) dashboard(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path != "/" {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
	_ = dashTmpl.Execute(w, map[string]any{
		"Version": version, "Color": s.color, "Role": s.role, "Meta": s.meta,
		"GoVersion": runtime.Version(), "Arch": runtime.GOARCH, "UID": os.Getuid(),
		"RootWritable": rootWritable(), "Started": s.startedAt.UTC().Format(time.RFC3339),
		"Upstream": s.upstream != "", "Now": fmt.Sprint(time.Now().UTC().Format(time.RFC3339)),
	})
}
