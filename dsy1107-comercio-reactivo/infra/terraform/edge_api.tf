# --- 1. ALB Publico (Frontend en subnets publicas) ---
resource "aws_lb" "public" {
  name               = "dsy1107-alb-public"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb_public.id]
  subnets            = [aws_subnet.public_a.id, aws_subnet.public_b.id]
}

resource "aws_lb_target_group" "frontend" {
  name     = "dsy1107-tg-frontend"
  port     = 8080
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id
  health_check {
    path                = "/health"
    interval            = 30
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "public_http" {
  load_balancer_arn = aws_lb.public.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.frontend.arn
  }
}

# --- 2. ALB Interno (BFF en subnets privadas de aplicacion) ---
resource "aws_lb" "internal" {
  name               = "dsy1107-alb-internal"
  internal           = true
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb_internal.id]
  subnets            = [aws_subnet.private_app_a.id, aws_subnet.private_app_b.id]
}

resource "aws_lb_target_group" "bff" {
  name     = "dsy1107-tg-bff"
  port     = 8000
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id
  health_check {
    path                = "/health"
    interval            = 30
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "internal_http" {
  load_balancer_arn = aws_lb.internal.arn
  port              = 80
  protocol          = "HTTP"
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.bff.arn
  }
}

# --- Conectar Manager y ASG de Workers a ambos Target Groups (Swarm ingress mesh) ---
resource "aws_lb_target_group_attachment" "mgr_frontend" {
  target_group_arn = aws_lb_target_group.frontend.arn
  target_id        = aws_instance.swarm_manager.id
  port             = 8080
}

resource "aws_lb_target_group_attachment" "mgr_bff" {
  target_group_arn = aws_lb_target_group.bff.arn
  target_id        = aws_instance.swarm_manager.id
  port             = 8000
}

resource "aws_autoscaling_attachment" "asg_frontend" {
  autoscaling_group_name = aws_autoscaling_group.swarm_workers.id
  lb_target_group_arn    = aws_lb_target_group.frontend.arn
}

resource "aws_autoscaling_attachment" "asg_bff" {
  autoscaling_group_name = aws_autoscaling_group.swarm_workers.id
  lb_target_group_arn    = aws_lb_target_group.bff.arn
}

# --- 3. VPC Link + API Gateway HTTP API ---
resource "aws_apigatewayv2_vpc_link" "main" {
  name               = "dsy1107-vpc-link"
  security_group_ids = [aws_security_group.alb_internal.id]
  subnet_ids         = [aws_subnet.private_app_a.id, aws_subnet.private_app_b.id]
}

resource "aws_apigatewayv2_api" "http_api" {
  name          = "dsy1107-http-api"
  protocol_type = "HTTP"
  cors_configuration {
    allow_origins = ["*"]
    allow_methods = ["GET", "POST", "OPTIONS"]
    allow_headers = ["Authorization", "Content-Type"]
  }
}

resource "aws_apigatewayv2_integration" "bff_vpc_link" {
  api_id             = aws_apigatewayv2_api.http_api.id
  integration_type   = "HTTP_PROXY"
  integration_method = "ANY"
  connection_type    = "VPC_LINK"
  connection_id      = aws_apigatewayv2_vpc_link.main.id
  integration_uri    = aws_lb_listener.internal_http.arn
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http_api.id
  name        = "$default"
  auto_deploy = true
}

output "frontend_url" {
  value = "http://${aws_lb.public.dns_name}"
}

output "api_gateway_url" {
  value = aws_apigatewayv2_api.http_api.api_endpoint
}
