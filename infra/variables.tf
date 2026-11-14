variable "resource_group" {
  description = "Existing Azure Resource Group name"
  type        = string
  default     = "Devops"
}

variable "location" {
  description = "Azure region for all resources"
  type        = string
  default     = "germanywestcentral"
}

variable "subscription_id" {
  description = "Optional Azure Subscription ID override"
  type        = string
  default     = ""
}

variable "ssh_public_key" {
  description = "SSH public key for the studi admin user on the VM"
  type        = string
  default     = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPlaceholderForLocalPlanOnly studi@studifoto"
}

variable "fh_network_cidrs" {
  description = "CIDR blocks allowed to access TCP port 22 (SSH) - FH JOANNEUM network and CI runner"
  type        = list(string)
  default = [
    "193.170.32.0/21"
  ]
}
