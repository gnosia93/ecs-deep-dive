#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { AwsSolutionsChecks } from 'cdk-nag';
import { loadConfig } from '../lib/config';
import { FoundationStack } from '../lib/foundation-stack';
import { SupplyChainStack } from '../lib/supply-chain-stack';
import { ServiceStack } from '../lib/service-stack';
import { ComplianceStack } from '../lib/compliance-stack';
import { InsecureDemoStack } from '../lib/insecure-demo-stack';
import { GameDayStack } from '../lib/gameday-stack';
import { applyNagSuppressions } from '../lib/nag-suppressions';

const app = new cdk.App();
const config = loadConfig(app.node);
// 리전 우선순위: -c region=... > WORKSHOP_REGION > ap-northeast-2(서울)
// (AWS_REGION 이 다른 값으로 잡혀 있어도 워크샵 리전이 흔들리지 않도록 명시적으로 고정)
const env = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: app.node.tryGetContext('region') ?? process.env.WORKSHOP_REGION ?? 'ap-northeast-2',
};
const P = 'EcsDd';

const foundation = new FoundationStack(app, `${P}-Foundation`, { env, config, description: 'ECS deep dive - Lab 00 foundation' });
const supplyChain = new SupplyChainStack(app, `${P}-SupplyChain`, { env, config, foundation, description: 'ECS deep dive - Lab 04 image ingest pipeline' });
const compliance = new ComplianceStack(app, `${P}-Compliance`, { env, config, foundation, description: 'ECS deep dive - Lab 03/11 detection & evidence' });
const service = new ServiceStack(app, `${P}-Service`, { env, config, foundation, description: 'ECS deep dive - Lab 02~08 services' });
const gameday = new GameDayStack(app, `${P}-GameDay`, { env, config, foundation, service, description: 'ECS deep dive - Lab 09 FIS' });
const stacks: cdk.Stack[] = [foundation, supplyChain, compliance, service, gameday];

if (config.insecureDemo) {
  stacks.push(new InsecureDemoStack(app, `${P}-InsecureDemo`, { env, config, foundation, description: 'ECS deep dive - Lab 03 INSECURE demo (do not use in prod)' }));
}

for (const s of stacks) cdk.Tags.of(s).add('Project', 'ecs-deep-dive');

// cdk-nag: AWS Solutions 규칙팩으로 "보안 리뷰"를 합성 시점에 자동화. -c nag=false 로 끌 수 있음
if (app.node.tryGetContext('nag') !== 'false' && app.node.tryGetContext('nag') !== false) {
  cdk.Validations.of(app).addPlugins(new AwsSolutionsChecks(app, { verbose: true }));
  for (const s of stacks) applyNagSuppressions(s);
}
