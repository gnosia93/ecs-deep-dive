import * as iam from 'aws-cdk-lib/aws-iam';
import * as kms from 'aws-cdk-lib/aws-kms';

/**
 * 다른 스택의 KMS 키에 대한 권한을 "자격 증명 기반 정책"으로 부여합니다.
 * key.grant*() 는 키 정책(Foundation 스택)을 수정하므로 스택 간 순환 참조를 만듭니다.
 * 키 정책은 계정 루트에 IAM 위임을 허용하므로 자격 증명 정책만으로 충분합니다.
 */
export function allowKey(grantee: iam.IGrantable, key: kms.IKey, ...actions: string[]) {
  return iam.Grant.addToPrincipal({ grantee, actions, resourceArns: [key.keyArn] });
}
