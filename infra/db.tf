# Dedicated PostgreSQL VM with separate persistent Managed Disk
resource "azurerm_network_interface" "db" {
  name                = "db-1-nic"
  location            = var.location
  resource_group_name = var.resource_group

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.app.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.0.0.21"
  }
}

resource "azurerm_network_interface_application_security_group_association" "db" {
  network_interface_id          = azurerm_network_interface.db.id
  application_security_group_id = azurerm_application_security_group.data.id
}

resource "azurerm_linux_virtual_machine" "db" {
  name                  = "db-1"
  computer_name         = "db-1"
  resource_group_name   = var.resource_group
  location              = var.location
  size                  = "Standard_B2s" # B2s only
  admin_username        = "studi"
  network_interface_ids = [azurerm_network_interface.db.id]
  custom_data           = filebase64("cloud-init/db.yaml")

  admin_ssh_key {
    username   = "studi"
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "db-1-osdisk"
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

resource "azurerm_managed_disk" "db_data" {
  name                 = "db-1-datadisk"
  location             = var.location
  resource_group_name  = var.resource_group
  storage_account_type = "StandardSSD_LRS"
  create_option        = "Empty"
  disk_size_gb         = 32
}

resource "azurerm_virtual_machine_data_disk_attachment" "db_data" {
  managed_disk_id    = azurerm_managed_disk.db_data.id
  virtual_machine_id = azurerm_linux_virtual_machine.db.id
  lun                = 0
  caching            = "ReadWrite"
}

# Dedicated Redis VM for shared stateless session store
resource "azurerm_network_interface" "redis" {
  name                = "redis-1-nic"
  location            = var.location
  resource_group_name = var.resource_group

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.app.id
    private_ip_address_allocation = "Static"
    private_ip_address            = "10.0.0.22"
  }
}

resource "azurerm_network_interface_application_security_group_association" "redis" {
  network_interface_id          = azurerm_network_interface.redis.id
  application_security_group_id = azurerm_application_security_group.data.id
}

resource "azurerm_linux_virtual_machine" "redis" {
  name                  = "redis-1"
  computer_name         = "redis-1"
  resource_group_name   = var.resource_group
  location              = var.location
  size                  = "Standard_B2s" # B2s only
  admin_username        = "studi"
  network_interface_ids = [azurerm_network_interface.redis.id]
  custom_data           = filebase64("cloud-init/app.yaml")

  admin_ssh_key {
    username   = "studi"
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "redis-1-osdisk"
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
