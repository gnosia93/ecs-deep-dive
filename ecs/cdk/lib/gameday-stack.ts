import * as cdk from 'aws-cdk-lib';
import * as fis from 'aws-cdk-lib/aws-fis';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import { Construct } from 'constructs';
import { WorkshopConfig } from './config';
import { FoundationStack } from './foundation-stack';
import { ServiceStack } from './service-stack';

export interface GameDayStackProps extends cdk.StackProps {
  readonly config: WorkshopConfig;
  readonly foundation: FoundationStack;
  readonly service: ServiceStack;
}

/**
 * Lab 09 - GameDay (AWS FIS)
 *
 *  실험 1: api 태스크 30% 강제 종료      → 용량 회복 시간, 5xx 가 생기는지(graceful shutdown 검증)
 *  실험 2: backend 태스크 50% 강제 종료  → Service Connect 의 outlier detection/재시도가 흡수하는지
 *  실험 3: api 태스크 1개 남기고 전부 종료 → 대규모 장애 시 스케일아웃 속도(이미지 pull, SOCI 효과)
 *
 *  모든 실험의 중지 조건: api 5xx 비율 알람 (ALARM 이면 즉시 중단)
 */
export class GameDayStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: GameDayStackProps) {
    super(scope, id, props);
    const { config: c, foundation: f, service: s } = props;
    const p = c.prefix;

    const logGroup = new logs.LogGroup(this, 'FisLogs', {
      logGroupName: `/${p}/fis`,
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const role = new iam.Role(this, 'FisRole', {
      assumedBy: new iam.ServicePrincipal('fis.amazonaws.com', {
        conditions: { StringEquals: { 'aws:SourceAccount': this.account } },
      }),
    });
    role.addToPolicy(new iam.PolicyStatement({
      actions: ['ecs:StopTask', 'ecs:DescribeTasks', 'ecs:ListTasks'],
      resources: ['*'],
      conditions: { ArnEquals: { 'ecs:cluster': f.cluster.clusterArn } },
    }));
    role.addToPolicy(new iam.PolicyStatement({ actions: ['ecs:DescribeTasks', 'ecs:ListTasks'], resources: ['*'] }));
    role.addToPolicy(new iam.PolicyStatement({
      actions: ['logs:CreateLogDelivery', 'logs:PutResourcePolicy', 'logs:DescribeResourcePolicies', 'logs:DescribeLogGroups'],
      resources: ['*'],
    }));

    const experiment = (id: string, description: string, serviceName: string, selection: string) =>
      new fis.CfnExperimentTemplate(this, id, {
        description,
        roleArn: role.roleArn,
        tags: { Name: `${p}-${id}` },
        stopConditions: [{ source: 'aws:cloudwatch:alarm', value: s.errorAlarm.alarmArn }],
        targets: {
          tasks: {
            resourceType: 'aws:ecs:task',
            selectionMode: selection,
            parameters: { cluster: f.cluster.clusterName, service: serviceName },
          },
        },
        actions: {
          stop: { actionId: 'aws:ecs:stop-task', targets: { Tasks: 'tasks' } },
        },
        logConfiguration: { logSchemaVersion: 2, cloudWatchLogsConfiguration: { LogGroupArn: logGroup.logGroupArn } },
        experimentOptions: { accountTargeting: 'single-account', emptyTargetResolutionMode: 'fail' },
      });

    const e1 = experiment('StopApi30', 'api 태스크 30% 종료', s.api.service.serviceName, 'PERCENT(30)');
    const e2 = experiment('StopBackend50', 'backend 태스크 50% 종료', s.backend.service.serviceName, 'PERCENT(50)');
    const e3 = experiment('StopApiAllButOne', 'api 태스크 대량 종료 (스케일아웃/콜드스타트 검증)', s.api.service.serviceName, 'PERCENT(90)');

    new cdk.CfnOutput(this, 'ExperimentStopApi30', { value: e1.attrId });
    new cdk.CfnOutput(this, 'ExperimentStopBackend50', { value: e2.attrId });
    new cdk.CfnOutput(this, 'ExperimentStopApiMass', { value: e3.attrId });
  }
}
