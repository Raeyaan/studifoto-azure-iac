# User-Assigned Managed Identity for stateless app VMs (works cleanly for both in-place upgrades and fresh applies)
resource "azurerm_user_assigned_identity" "app" {
  name                = "studifoto-app-identity"
  resource_group_name = var.resource_group
  location            = var.location
}

# Azure Blob Storage Account (private, zero account keys, Managed Identity only)
resource "azurerm_storage_account" "sa" {
  name                            = "studifoto${var.storage_suffix}"
  resource_group_name             = var.resource_group
  location                        = var.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  min_tls_version                 = "TLS1_2"
}

resource "azurerm_storage_container" "photos" {
  name                  = "photos"
  storage_account_id    = azurerm_storage_account.sa.id
  container_access_type = "private"
}

# Grant app VM Managed Identity Storage Blob Data Contributor access on the storage account
resource "azurerm_role_assignment" "app_blob" {
  scope                = azurerm_storage_account.sa.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}
