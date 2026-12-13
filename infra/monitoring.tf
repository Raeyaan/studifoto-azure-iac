resource "azurerm_network_interface" "mon" {
  name                = "mon-1-nic"
  location            = var.location
  resource_group_name = var.resource_group

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.app.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.0.0.31"
  }
}

resource "azurerm_network_interface_application_security_group_association" "mon" {
  network_interface_id          = azurerm_network_interface.mon.id
  application_security_group_id = azurerm_application_security_group.mon.id
}

resource "azurerm_linux_virtual_machine" "mon" {
  name                  = "mon-1"
  computer_name         = "mon-1"
  resource_group_name   = var.resource_group
  location              = var.location
  size                  = "Standard_B2s" # B2s only
  admin_username        = "studi"
  network_interface_ids = [azurerm_network_interface.mon.id]
  custom_data           = filebase64("cloud-init/app.yaml")

  admin_ssh_key {
    username   = "studi"
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "mon-1-osdisk"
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
