variable "db_password" {
  description = "Password de PostgreSQL RDS"
  type        = string
  sensitive   = true
  default     = "ComercioReactivo2026!"
}

# AMI oficial de Amazon Linux 2023 (incluye SSM Agent preinstalado)
data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]
  filter {
    name   = "name"
    values = ["al2023-ami-2023*-x86_64"]
  }
}

# --- RDS PostgreSQL Privado (en subnets de datos aisladas) ---
resource "aws_db_subnet_group" "rds_subnets" {
  name       = "dsy1107-rds-subnets"
  subnet_ids = [aws_subnet.private_db_a.id, aws_subnet.private_db_b.id]
  tags       = { Name = "dsy1107-rds-subnets" }
}

resource "aws_db_instance" "postgres" {
  identifier             = "dsy1107-postgres"
  engine                 = "postgres"
  engine_version         = "16"
  instance_class         = "db.t3.micro"
  allocated_storage      = 20
  db_name                = "comercio_reactivo"
  username               = "app_user"
  password               = var.db_password
  db_subnet_group_name   = aws_db_subnet_group.rds_subnets.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false
  backup_retention_period = 1
  skip_final_snapshot    = true
  tags                   = { Name = "dsy1107-postgres" }
}

locals {
  docker_bootstrap = <<-EOF
    #!/bin/bash
    dnf update -y
    dnf install -y docker
    systemctl enable --now docker
    usermod -aG docker ec2-user || true
    usermod -aG docker ssm-user || true
  EOF
}

# --- 2 EC2 Dedicadas para Kafka ---
resource "aws_instance" "kafka_01" {
  ami                    = data.aws_ami.al2023.id
  instance_type          = "t3.small"
  subnet_id              = aws_subnet.private_app_a.id
  vpc_security_group_ids = [aws_security_group.kafka.id]
  iam_instance_profile   = "LabInstanceProfile"
  user_data              = local.docker_bootstrap
  tags                   = { Name = "kafka-01" }
}

resource "aws_instance" "kafka_02" {
  ami                    = data.aws_ami.al2023.id
  instance_type          = "t3.small"
  subnet_id              = aws_subnet.private_app_b.id
  vpc_security_group_ids = [aws_security_group.kafka.id]
  iam_instance_profile   = "LabInstanceProfile"
  user_data              = local.docker_bootstrap
  tags                   = { Name = "kafka-02" }
}

# --- EC2 Fija: Docker Swarm Manager (fuera del ASG) ---
resource "aws_instance" "swarm_manager" {
  ami                    = data.aws_ami.al2023.id
  instance_type          = "t3.small"
  subnet_id              = aws_subnet.private_app_a.id
  vpc_security_group_ids = [aws_security_group.swarm.id]
  iam_instance_profile   = "LabInstanceProfile"
  user_data              = local.docker_bootstrap
  tags                   = { Name = "swarm-manager-1" }
}

# --- Outputs para los siguientes pasos ---
output "rds_endpoint" {
  value = aws_db_instance.postgres.address
}
output "kafka_01_id" {
  value = aws_instance.kafka_01.id
}
output "kafka_01_ip" {
  value = aws_instance.kafka_01.private_ip
}
output "kafka_02_id" {
  value = aws_instance.kafka_02.id
}
output "kafka_02_ip" {
  value = aws_instance.kafka_02.private_ip
}
output "swarm_manager_id" {
  value = aws_instance.swarm_manager.id
}
output "swarm_manager_ip" {
  value = aws_instance.swarm_manager.private_ip
}
