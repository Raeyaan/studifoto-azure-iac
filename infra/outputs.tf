output "public_ip" {
  description = "Public IP address of the HAProxy load balancer (lb-1)"
  value       = azurerm_public_ip.lb.ip_address
}

output "lb_public_ip" {
  description = "Public IP address of the HAProxy load balancer (lb-1)"
  value       = azurerm_public_ip.lb.ip_address
}

output "app_url" {
  description = "Public HTTP URL of StudiFoto behind HAProxy"
  value       = "http://${azurerm_public_ip.lb.ip_address}"
}

output "app_private_ips" {
  description = "Comma-separated private IPs of the stateless StudiFoto app VMs"
  value       = join(",", [for nic in azurerm_network_interface.app_vm : nic.private_ip_address])
}

output "db_private_ip" {
  description = "Private IP address of the PostgreSQL VM (db-1)"
  value       = azurerm_network_interface.db.private_ip_address
}

output "redis_private_ip" {
  description = "Private IP address of the Redis VM (redis-1)"
  value       = azurerm_network_interface.redis.private_ip_address
}

output "mon_private_ip" {
  description = "Private IP address of the Prometheus/Grafana monitoring VM (mon-1)"
  value       = azurerm_network_interface.mon.private_ip_address
}

output "storage_account_name" {
  description = "Azure Storage Account name for StudiFoto photos"
  value       = azurerm_storage_account.sa.name
}

output "storage_account_url" {
  description = "HTTPS Blob service endpoint for Azure Blob Storage"
  value       = trimsuffix(azurerm_storage_account.sa.primary_blob_endpoint, "/")
}

output "storage_container_name" {
  description = "Private Blob container name for photos"
  value       = azurerm_storage_container.photos.name
}

output "app_identity_client_id" {
  description = "Client ID (non-secret) of the User-Assigned Managed Identity attached to app VMs"
  value       = azurerm_user_assigned_identity.app.client_id
}
