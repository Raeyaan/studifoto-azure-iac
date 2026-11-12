resource "azurerm_linux_virtual_machine" "app" {
  name                  = "app-1"
  resource_group_name   = var.resource_group
  location              = var.location
  size                  = "Standard_B2s" # B2s only
  admin_username        = "studi"
  network_interface_ids = [azurerm_network_interface.app.id]
  custom_data           = filebase64("cloud-init/app.yaml")

  admin_ssh_key {
    username   = "studi"
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "app-1-osdisk"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
  }

  source_image_reference {
    publisher = "Debian"
    offer     = "debian-13"
    sku       = "13-gen2"
    version   = "latest"
  }
}
