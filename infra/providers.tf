terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }

  backend "http" {}
}

provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id != "" ? var.subscription_id : null
  resource_provider_registrations = "none"
  storage_use_azuread             = true
}
