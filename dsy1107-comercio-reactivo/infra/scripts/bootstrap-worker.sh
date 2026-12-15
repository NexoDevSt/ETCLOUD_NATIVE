#!/usr/bin/env bash
set -euo pipefail

REGION="us-east-1"
LIFECYCLE_HOOK_NAME="swarm-worker-launch-hook"
ASG_NAME="dsy1107-swarm-workers-asg"
INSTANCE_ID=$(curl -s http://169.254.169.254/latest/meta-data/instance-id)

complete_hook() {
  local result="$1"
  aws autoscaling complete-lifecycle-action     --region "$REGION"     --lifecycle-hook-name "$LIFECYCLE_HOOK_NAME"     --auto-scaling-group-name "$ASG_NAME"     --lifecycle-action-result "$result"     --instance-id "$INSTANCE_ID"
}

trap 'complete_hook ABANDON' ERR

systemctl enable --now docker

MANAGER_IP=$(aws ssm get-parameter --region "$REGION" --name "/dsy1107/swarm/manager_ip" --query "Parameter.Value" --output text)
JOIN_TOKEN=$(aws ssm get-parameter --region "$REGION" --name "/dsy1107/swarm/worker_token" --with-decryption --query "Parameter.Value" --output text)

docker swarm join --token "$JOIN_TOKEN" "${MANAGER_IP}:2377"

STATE=$(docker info --format '{{.Swarm.LocalNodeState}}')
if [ "$STATE" != "active" ]; then
  echo "Error: nodo no quedo en estado active ($STATE)"
  complete_hook ABANDON
  exit 1
fi

complete_hook CONTINUE
