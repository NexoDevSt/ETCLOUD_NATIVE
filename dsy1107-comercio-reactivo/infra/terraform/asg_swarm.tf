locals {
  worker_userdata = <<-EOF
    #!/bin/bash
    set -euo pipefail

    REGION="us-east-1"
    HOOK_NAME="swarm-worker-launch-hook"
    ASG_NAME="dsy1107-swarm-workers-asg"
    TOKEN_META=$(curl -s -X PUT "http://169.254.169.254/latest/api/token" -H "X-aws-ttl-seconds: 21600")
    INSTANCE_ID=$(curl -s -H "X-aws-metadata-token: $TOKEN_META" http://169.254.169.254/latest/meta-data/instance-id)

    complete_hook() {
      aws autoscaling complete-lifecycle-action \
        --region "$REGION" \
        --lifecycle-hook-name "$HOOK_NAME" \
        --auto-scaling-group-name "$ASG_NAME" \
        --lifecycle-action-result "$1" \
        --instance-id "$INSTANCE_ID" || true
    }

    trap 'complete_hook ABANDON' ERR

    dnf install -y docker
    systemctl enable --now docker
    usermod -aG docker ec2-user || true
    usermod -aG docker ssm-user || true

    MANAGER_IP=$(aws ssm get-parameter --region "$REGION" --name "/dsy1107/swarm/manager_ip" --query "Parameter.Value" --output text)
    JOIN_TOKEN=$(aws ssm get-parameter --region "$REGION" --name "/dsy1107/swarm/worker_token" --with-decryption --query "Parameter.Value" --output text)

    docker swarm join --token "$JOIN_TOKEN" "$MANAGER_IP:2377"

    STATE=$(docker info --format '{{.Swarm.LocalNodeState}}')
    if [ "$STATE" != "active" ]; then
      complete_hook ABANDON
      exit 1
    fi

    complete_hook CONTINUE
  EOF
}

resource "aws_launch_template" "swarm_worker" {
  name_prefix   = "dsy1107-swarm-worker-"
  image_id      = data.aws_ami.al2023.id
  instance_type = "t3.small"

  iam_instance_profile {
    name = "LabInstanceProfile"
  }

  vpc_security_group_ids = [aws_security_group.swarm.id]
  user_data              = base64encode(local.worker_userdata)

  tag_specifications {
    resource_type = "instance"
    tags = {
      Name = "swarm-worker-asg"
    }
  }
}

resource "aws_autoscaling_group" "swarm_workers" {
  name                      = "dsy1107-swarm-workers-asg"
  vpc_zone_identifier       = [aws_subnet.private_app_a.id, aws_subnet.private_app_b.id]
  min_size                  = 1
  desired_capacity          = 1
  max_size                  = 2
  wait_for_capacity_timeout = "0"

  launch_template {
    id      = aws_launch_template.swarm_worker.id
    version = "$Latest"
  }

  initial_lifecycle_hook {
    name                 = "swarm-worker-launch-hook"
    default_result       = "CONTINUE"
    heartbeat_timeout    = 300
    lifecycle_transition = "autoscaling:EC2_INSTANCE_LAUNCHING"
  }
}

resource "aws_autoscaling_policy" "workers_cpu" {
  name                   = "dsy1107-workers-cpu-policy"
  autoscaling_group_name = aws_autoscaling_group.swarm_workers.name
  policy_type            = "TargetTrackingScaling"

  target_tracking_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ASGAverageCPUUtilization"
    }
    target_value = 70.0
  }
}
