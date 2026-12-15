#!/bin/sh
set -eu

DISK="/dev/disk/azure/scsi1/lun0"
MOUNT_DIR="/mnt/pgdata"

if ! mountpoint -q "$MOUNT_DIR"; then
  echo "Waiting for Azure Managed Disk at $DISK..."
  for _ in $(seq 1 30); do
    [ -b "$DISK" ] && break
    sleep 2
  done
  if [ ! -b "$DISK" ]; then
    echo "ERROR: Managed disk $DISK not found!" >&2
    exit 1
  fi

  if ! sudo blkid "$DISK" >/dev/null 2>&1; then
    echo "Formatting new Managed Disk $DISK with ext4..."
    sudo mkfs.ext4 -F "$DISK"
  else
    echo "Existing filesystem detected on $DISK; preserving data."
  fi

  sudo mkdir -p "$MOUNT_DIR"
  UUID=$(sudo blkid -s UUID -o value "$DISK")
  if ! grep -q "$UUID" /etc/fstab; then
    echo "UUID=$UUID $MOUNT_DIR ext4 defaults,nofail 0 2" | sudo tee -a /etc/fstab >/dev/null
  fi
  sudo mount "$MOUNT_DIR"
fi

sudo mkdir -p "$MOUNT_DIR/postgres"
echo "Managed disk mounted cleanly at $MOUNT_DIR:"
df -h "$MOUNT_DIR"
