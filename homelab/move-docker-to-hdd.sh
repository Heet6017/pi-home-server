#!/usr/bin/env bash
# Move Docker, containerd and Coolify data from the SD card to the 1 TB NTFS drive.
# NTFS can't hold Docker's overlay storage, so the data lives in an ext4 image file
# on the drive (/mnt/hdd/docker-data.img), loop-mounted at /mnt/docker-data and
# bind-mounted back onto the original paths. No Docker/containerd config is changed.
# Old SD copies are kept as *.old-sd until you delete them.
#
# Rollback: stop docker/containerd, remove the 4 lines tagged "docker-data" from
# /etc/fstab (backup: /etc/fstab.bak-docker-data), umount the bind mounts and
# /mnt/docker-data, then `mv X.old-sd X` for each dir and start docker again.
set -euo pipefail

IMG=/mnt/hdd/docker-data.img
SIZE=150G
MNT=/mnt/docker-data
DIRS=(/var/lib/docker /var/lib/containerd /data/coolify)

[ "$(id -u)" = 0 ] || { echo "Run with sudo"; exit 1; }
mountpoint -q /mnt/hdd || { echo "/mnt/hdd is not mounted"; exit 1; }
[ -e "$IMG" ] && { echo "$IMG already exists, stopping"; exit 1; }
grep -q docker-data /etc/fstab && { echo "fstab already has docker-data lines, stopping"; exit 1; }

echo "== 1/6 creating $SIZE ext4 image on the hard disk"
(umask 077; fallocate -l "$SIZE" "$IMG")
chown root:root "$IMG" 2>/dev/null || true
chmod 600 "$IMG" 2>/dev/null || true
if [ "$(stat -c '%u:%a' "$IMG")" != "0:600" ]; then
  echo "WARNING: this mount ignores file permissions, so other users on this Pi can read $IMG."
  echo "Hide it from Samba too: see homelab/README.md"
fi
mkfs.ext4 -q -F -L docker-data "$IMG"
mkdir -p "$MNT"
mount -o loop "$IMG" "$MNT"

echo "== 2/6 stopping Docker"
systemctl stop docker.socket docker containerd

echo "== 3/6 copying data (a few minutes)"
for d in "${DIRS[@]}"; do
  name=$(basename "$d")
  mkdir -p "$MNT/$name"
  [ -d "$d" ] && rsync -aHAXS "$d/" "$MNT/$name/"
  chmod --reference="$d" "$MNT/$name" 2>/dev/null || true
  chown --reference="$d" "$MNT/$name" 2>/dev/null || true
done

echo "== 4/6 keeping SD copies as *.old-sd and adding mounts"
for d in "${DIRS[@]}"; do
  mv "$d" "$d.old-sd"
  mkdir -p "$d"
done
cp /etc/fstab /etc/fstab.bak-docker-data
cat >> /etc/fstab <<EOF
$IMG $MNT ext4 loop,nofail,x-systemd.requires-mounts-for=/mnt/hdd 0 0 # docker-data
$MNT/docker /var/lib/docker none bind,nofail,x-systemd.requires-mounts-for=$MNT 0 0 # docker-data
$MNT/containerd /var/lib/containerd none bind,nofail,x-systemd.requires-mounts-for=$MNT 0 0 # docker-data
$MNT/coolify /data/coolify none bind,nofail,x-systemd.requires-mounts-for=$MNT 0 0 # docker-data
EOF
systemctl daemon-reload
mount /var/lib/docker
mount /var/lib/containerd
mount /data/coolify

echo "== 5/6 making Docker wait for the hard disk at boot"
for svc in docker containerd; do
  mkdir -p /etc/systemd/system/$svc.service.d
  printf '[Unit]\nRequiresMountsFor=/var/lib/docker /var/lib/containerd /data/coolify\n' \
    > /etc/systemd/system/$svc.service.d/docker-data.conf
done
systemctl daemon-reload

echo "== 6/6 starting Docker"
systemctl start containerd docker
sleep 20
docker ps --format '{{.Names}}  {{.Status}}'
echo
findmnt -no SOURCE,TARGET /var/lib/docker /var/lib/containerd /data/coolify
df -h / "$MNT"
echo
echo "DONE. Once Coolify works, free the SD card with:"
echo "  sudo rm -rf /var/lib/docker.old-sd /var/lib/containerd.old-sd /data/coolify.old-sd"
