resource "azurerm_virtual_network" "main" {
  name                = "studifoto-vnet"
  address_space       = ["10.0.0.0/16"]
  location            = var.location
  resource_group_name = var.resource_group
}

resource "azurerm_subnet" "app" {
  name                 = "studifoto-subnet"
  resource_group_name  = var.resource_group
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.0.0.0/24"]
}

# Application Security Groups (Layer-based micro-segmentation)
resource "azurerm_application_security_group" "edge" {
  name                = "asg-edge"
  location            = var.location
  resource_group_name = var.resource_group
}

resource "azurerm_application_security_group" "app" {
  name                = "asg-app"
  location            = var.location
  resource_group_name = var.resource_group
}

resource "azurerm_application_security_group" "data" {
  name                = "asg-data"
  location            = var.location
  resource_group_name = var.resource_group
}

resource "azurerm_application_security_group" "mon" {
  name                = "asg-mon"
  location            = var.location
  resource_group_name = var.resource_group
}

# Only the load balancer (asg-edge) has a public IP
resource "azurerm_public_ip" "lb" {
  name                = "lb-1-pip"
  location            = var.location
  resource_group_name = var.resource_group
  allocation_method   = "Static"
  sku                 = "Standard"
}

# Subnet-level NSG using ASGs: only the entry point is public; every further layer
# is reachable strictly from the layer in front of it (plus monitoring scrape).
resource "azurerm_network_security_group" "main" {
  name                = "studifoto-nsg"
  location            = var.location
  resource_group_name = var.resource_group

  security_rule {
    name                                       = "Allow-HTTP-80-Internet-to-Edge"
    priority                                   = 100
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "80"
    source_address_prefix                      = "*"
    destination_application_security_group_ids = [azurerm_application_security_group.edge.id]
  }

  security_rule {
    name                                       = "Allow-SSH-22-Admin-to-Edge"
    priority                                   = 110
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "22"
    source_address_prefixes                    = var.allowed_ssh_cidrs
    destination_application_security_group_ids = [azurerm_application_security_group.edge.id]
  }

  security_rule {
    name                                       = "Allow-SSH-22-Edge-to-App"
    priority                                   = 120
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "22"
    source_application_security_group_ids      = [azurerm_application_security_group.edge.id]
    destination_application_security_group_ids = [azurerm_application_security_group.app.id]
  }

  security_rule {
    name                                       = "Allow-SSH-22-Edge-to-Data"
    priority                                   = 121
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "22"
    source_application_security_group_ids      = [azurerm_application_security_group.edge.id]
    destination_application_security_group_ids = [azurerm_application_security_group.data.id]
  }

  security_rule {
    name                                       = "Allow-SSH-22-Edge-to-Mon"
    priority                                   = 122
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "22"
    source_application_security_group_ids      = [azurerm_application_security_group.edge.id]
    destination_application_security_group_ids = [azurerm_application_security_group.mon.id]
  }

  security_rule {
    name                                       = "Allow-App-8080-Edge-to-App"
    priority                                   = 130
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "8080"
    source_application_security_group_ids      = [azurerm_application_security_group.edge.id]
    destination_application_security_group_ids = [azurerm_application_security_group.app.id]
  }

  security_rule {
    name                                       = "Allow-PG-5432-App-to-Data"
    priority                                   = 140
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "5432"
    source_application_security_group_ids      = [azurerm_application_security_group.app.id]
    destination_application_security_group_ids = [azurerm_application_security_group.data.id]
  }

  security_rule {
    name                                       = "Allow-Redis-6379-App-to-Data"
    priority                                   = 150
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "6379"
    source_application_security_group_ids      = [azurerm_application_security_group.app.id]
    destination_application_security_group_ids = [azurerm_application_security_group.data.id]
  }

  security_rule {
    name                                       = "Allow-Metrics-8080-Mon-to-App"
    priority                                   = 160
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "8080"
    source_application_security_group_ids      = [azurerm_application_security_group.mon.id]
    destination_application_security_group_ids = [azurerm_application_security_group.app.id]
  }

  security_rule {
    name                                       = "Allow-HAProxyStats-Mon-to-Edge"
    priority                                   = 170
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_range                     = "8404"
    source_application_security_group_ids      = [azurerm_application_security_group.mon.id]
    destination_application_security_group_ids = [azurerm_application_security_group.edge.id]
  }

  security_rule {
    name                                       = "Allow-MonUI-Edge-to-Mon"
    priority                                   = 180
    direction                                  = "Inbound"
    access                                     = "Allow"
    protocol                                   = "Tcp"
    source_port_range                          = "*"
    destination_port_ranges                    = ["3000", "9090"]
    source_application_security_group_ids      = [azurerm_application_security_group.edge.id]
    destination_application_security_group_ids = [azurerm_application_security_group.mon.id]
  }

  security_rule {
    name                       = "Deny-All-Other-Inbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }
}

resource "azurerm_subnet_network_security_group_association" "main" {
  subnet_id                 = azurerm_subnet.app.id
  network_security_group_id = azurerm_network_security_group.main.id
}
