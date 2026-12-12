#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { AwsSolutionsChecks } from 'cdk-nag';
import { loadConfig } from '../lib/config';
import { FoundationStack } from '../lib/foundation-stack';
import { ClusterStack } from '../lib/cluster-stack';
import { ComplianceStack } from '../lib/compliance-stack';
import { GameDayStack } from '../lib/gameday-stack';
import { applyNagSuppressions } from '../lib/nag-suppressions';

const app = new cdk.App();
const config = loadConfig(app.node);
const env = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: app.node.tryGetContext('region') ?? process.env.WORKSHOP_REGION ?? 'ap-northeast-2',
};
const P = 'EksDd';

const foundation = new FoundationStack(app, `${P}-Foundation`, { env, config, description: 'EKS deep dive - Lab 00 foundation' });
const cluster = new ClusterStack(app, `${P}-Cluster`, { env, config, foundation, description: 'EKS deep dive - Lab 00/02/03 Auto Mode cluster' });
const compliance = new ComplianceStack(app, `${P}-Compliance`, { env, config, foundation, cluster, description: 'EKS deep dive - Lab 03/11 detection & evidence' });
const gameday = new GameDayStack(app, `${P}-GameDay`, { env, config, foundation, cluster, description: 'EKS deep dive - Lab 09 FIS' });
const stacks: cdk.Stack[] = [foundation, cluster, compliance, gameday];

for (const s of stacks) cdk.Tags.of(s).add('Project', 'eks-deep-dive');

if (app.node.tryGetContext('nag') !== 'false' && app.node.tryGetContext('nag') !== false) {
  cdk.Validations.of(app).addPlugins(new AwsSolutionsChecks(app, { verbose: true }));
  for (const s of stacks) applyNagSuppressions(s);
}
