output "public_ip" {
  description = "Public IP address of the app-1 VM"
  value       = azurerm_public_ip.app.ip_address
}

output "app_url" {
  description = "Public HTTP URL of StudiFoto"
  value       = "http://${azurerm_public_ip.app.ip_address}"
}
