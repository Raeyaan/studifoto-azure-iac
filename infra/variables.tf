variable "resource_group" {
  description = "Existing Azure Resource Group name"
  type        = string
  default     = "studifoto-rg"
}

variable "location" {
  description = "Azure region for all resources"
  type        = string
  default     = "westeurope"
}

variable "subscription_id" {
  description = "Optional Azure Subscription ID override"
  type        = string
  default     = ""
}

variable "app_count" {
  description = "Number of stateless StudiFoto app server VMs"
  type        = number
  default     = 2
}

variable "storage_suffix" {
  description = "Globally unique lowercase alphanumeric suffix for the Azure Storage Account (studifoto<suffix>)"
  type        = string
  default     = "demo"
}

variable "ssh_public_key" {
  description = "SSH public key for the studi admin user on all VMs"
  type        = string
  default     = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPlaceholderForLocalPlanOnly studi@studifoto"
}

variable "allowed_ssh_cidrs" {
  description = "CIDR blocks allowed to access TCP port 22 (SSH) on the HAProxy jump host (admin network and CI runner)"
  type        = list(string)
  default = [
    "203.0.113.0/24"
  ]
}
