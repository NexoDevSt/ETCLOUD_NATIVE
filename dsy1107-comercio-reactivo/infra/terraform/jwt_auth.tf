resource "aws_apigatewayv2_authorizer" "entra_jwt" {
  api_id           = aws_apigatewayv2_api.http_api.id
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  name             = "entra-id-jwt-authorizer"

  jwt_configuration {
    audience = [
      "api://0c93c116-c78d-4b6b-850f-516efe6dfafd",
      "0c93c116-c78d-4b6b-850f-516efe6dfafd"
    ]
    issuer = "https://login.microsoftonline.com/1b88165d-e4e4-494e-bd92-bf0ae95fcdf1/v2.0"
  }
}

resource "aws_apigatewayv2_route" "checkout" {
  api_id             = aws_apigatewayv2_api.http_api.id
  route_key          = "POST /api/checkout"
  target             = "integrations/${aws_apigatewayv2_integration.bff_vpc_link.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.entra_jwt.id
  authorization_scopes = ["ventas.access"]
}

resource "aws_apigatewayv2_route" "ventas_procesadas" {
  api_id             = aws_apigatewayv2_api.http_api.id
  route_key          = "GET /api/ventas-procesadas"
  target             = "integrations/${aws_apigatewayv2_integration.bff_vpc_link.id}"
  authorization_type = "JWT"
  authorizer_id      = aws_apigatewayv2_authorizer.entra_jwt.id
  authorization_scopes = ["ventas.access"]
}
