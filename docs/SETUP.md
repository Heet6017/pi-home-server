# Setup guide: Raspberry Pi home server, step by step

This is the exact path used to build the server in the photos: a **Raspberry Pi 4 Model B**, a **1 TB 2.5" USB hard disk** that already had data on it, a **Jio** home router, and a Windows laptop plus an iPhone as clients. Each step ends with a check so you know it worked before moving on.

Replace these placeholders with your own values:

| Placeholder | Example | Meaning |
|---|---|---|
| `<user>` | `pi` | The username you create in Raspberry Pi Imager |
| `<pi-ip>` | `192.168.1.50` | The Pi's fixed address on your home network |
| `<router-ip>` | `192.168.1.1` | Your router |
| `<ts-ip>` | `100.64.0.10` | The Pi's Tailscale address |

---

## 0. What you need

| Part | Why |
|---|---|
| Raspberry Pi 4 (2 GB+) or Pi 5 | The server. Pi 4/5 have USB 3 (blue ports) and gigabit Ethernet |
| **Official** USB-C power supply (5V 3A for Pi 4) | A 2.5" disk draws its power from the Pi. Weak chargers cause random disconnects |
| 2.5" USB hard disk | Powered over USB. A 3.5" disk needs its own power adapter |
| microSD card, 16 GB+ | Holds the operating system only |
| Ethernet cable to the router | 3–8× faster than the Pi 4's Wi-Fi |
| A box with ventilation holes | Keep the Pi's underside off bare metal so its solder points can't short |

---

## 1. Put the OS on the SD card (on your PC)

1. Install **Raspberry Pi Imager** from raspberrypi.com/software.
2. **Device:** Raspberry Pi 4. **OS:** Raspberry Pi OS (64-bit), Lite or desktop. **Storage:** the SD card. Check the size so you don't pick your PC's drive.
3. In **Customisation** set:
   - Hostname (e.g. `pi-server`)
   - Username and password: **write them down**
   - Wi-Fi name and password (handy for the first boot)
   - **Remote access → Enable SSH → password authentication**
4. Write, wait for **Done**, and put the card in the Pi.

✅ **Check:** after 3–5 minutes the green light stops flickering constantly.

> **No SD card?** A Pi 4 made after 2020 can boot straight from USB: flash the OS onto the disk instead. That **erases the disk**, so only do it if the disk is empty.

---

## 2. Connect from your PC over SSH

```powershell
ssh <user>@<hostname>.local
```

If Windows says *Could not resolve hostname*, find the Pi's IP in your router's device list (look for a "Raspberry Pi" device), then:

```powershell
ssh <user>@<the-ip-you-found>
```

Type `yes` the first time, then your password (nothing shows while you type).

✅ **Check:** the prompt changes to `<user>@<hostname>:~ $`.

> **Tip:** type the password within 2 minutes or the Pi closes the connection. To stop typing it at all, add an SSH key:
> ```powershell
> ssh-keygen -t ed25519
> type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh <user>@<pi-ip> "umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys"
> ```

Update everything first:

```bash
sudo apt update && sudo apt full-upgrade -y
```

---

## 3. Ethernet with a fixed address

Plug the Pi into the router with a cable. Then give the **Ethernet** connection a fixed IP, so your share address never changes:

```bash
nmcli -t -f NAME,UUID,DEVICE connection show --active
```

Copy the UUID of the `eth0` line, then:

```bash
sudo nmcli connection modify <eth0-uuid> ipv4.method manual \
  ipv4.addresses <pi-ip>/24 ipv4.gateway <router-ip> ipv4.dns <router-ip>
sudo nmcli connection up <eth0-uuid>
```

Your SSH session drops. Reconnect with `ssh <user>@<pi-ip>`.

✅ **Check:** `ip -4 -br addr` shows `eth0 ... <pi-ip>/24`.

> ⚠️ **Only one interface may have the fixed IP.** If you had set it on Wi-Fi earlier, switch Wi-Fi back to automatic, or Ethernet and Wi-Fi will fight over the same address:
> ```bash
> sudo nmcli connection modify <wlan0-uuid> ipv4.method auto ipv4.addresses '' ipv4.gateway '' ipv4.dns ''
> sudo nmcli connection up <wlan0-uuid>
> ```

Also reserve `<pi-ip>` for the Pi in your router's **DHCP reservation** page if it has one, so the router never gives that address to another device.

---

## 4. Mount the hard disk (keeping your data)

Plug the disk into a **blue** USB port and look at it:

```bash
lsblk -f
```

Find the ~931G partition (usually `sda1`) and note its **FSTYPE** and **UUID**.

> ⚠️ **Formatting erases everything.** The disk in this build was NTFS with data on it, so it was **not** formatted. Only run `mkfs`, `wipefs` or `parted` on an empty disk.

Mount it at boot:

```bash
sudo mkdir -p /mnt/hdd
# NTFS (a disk from Windows):
echo 'UUID=<uuid>  /mnt/hdd  ntfs3  defaults,nofail,uid=1000,gid=1000,umask=022  0  0' | sudo tee -a /etc/fstab
# or ext4 (a Linux-formatted disk):
# echo 'UUID=<uuid>  /mnt/hdd  ext4  defaults,nofail  0  2' | sudo tee -a /etc/fstab
sudo systemctl daemon-reload && sudo mount -a
```

`nofail` lets the Pi still boot if the disk is unplugged.

✅ **Check:** `df -h /mnt/hdd` shows ~916G and `ls /mnt/hdd` shows your files.

> If the desktop already auto-mounted the disk under `/media/...`, unmount it first: `sudo umount "/media/<user>/<label>"`.
> If NTFS won't mount (*dirty* / *wrong fs type*), plug it into Windows once, eject it safely, and try again.

---

## 5. Share it on the network (Samba)

```bash
sudo apt install -y samba
printf '\n[hdd]\n   path = /mnt/hdd\n   writeable = yes\n   browseable = yes\n   valid users = %s\n' "$USER" | sudo tee -a /etc/samba/smb.conf
sudo smbpasswd -a "$USER"
sudo systemctl restart smbd
```

`smbpasswd` sets the password you will type on Windows and iPhone.

✅ **Check:** in Windows File Explorer's address bar open `\\<pi-ip>\hdd` and log in with `<user>` and the Samba password.

---

## 6. Open your files on every device

| Device | How |
|---|---|
| **Windows** | File Explorer → `\\<pi-ip>\hdd`. To keep it, right-click **This PC → Map network drive**, pick `Z:`, tick **Reconnect at sign-in** |
| **iPhone / iPad** | **Files** app → ⋯ → **Connect to Server** → `smb://<pi-ip>` → Registered User |
| **Android** | A file manager with SMB support (e.g. CX File Explorer) → Network → SMB → `<pi-ip>` |
| **Mac** | Finder → Go → Connect to Server → `smb://<pi-ip>` |

Uploads and deletes work from all of them. **There is no recycle bin on a network share**: a delete is final.

---

## 7. Reach it from anywhere (Tailscale)

Many home connections (Jio included) sit behind **CGNAT**, so router port forwarding cannot work. Tailscale is a private, encrypted network that does.

On the Pi:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up        # open the link it prints and sign in
tailscale ip -4          # note this: it is <ts-ip>
```

Then install Tailscale on your laptop and phone and sign in with **the same account**.

In the admin console (login.tailscale.com → Machines), open the Pi's **⋯ → Disable key expiry**. Otherwise the Pi drops off after 180 days.

✅ **Check:** with phone Wi-Fi **off** and Tailscale **on**, open `smb://<ts-ip>` in the Files app.

| From anywhere | Address |
|---|---|
| Windows | `\\<ts-ip>\hdd` |
| iPhone Files | `smb://<ts-ip>` |
| Dashboard | `http://<ts-ip>:8080` |

---

## 8. Install the dashboard (and the ad blocker)

```bash
git clone https://github.com/Heet6017/pi-home-server.git
cd pi-home-server/dashboard
bash install.sh
```

The installer asks for:
1. a **dashboard password**
2. **Install the Pi-hole ad blocker too? [y/N]** → `y`. On Pi-hole's blue screens:
   - interface: **eth0**
   - upstream DNS: **Cloudflare** (or Google)
   - privacy mode: **0 Show everything** (so the dashboard can show stats)
   - everything else: Enter
3. an **ad blocker password**

✅ **Check:** open `http://<pi-ip>:8080` and log in.

See [the dashboard README](../dashboard/README.md) for everything it shows.

---

## 9. Turn on ad blocking for your devices

Pi-hole only filters devices that ask it for DNS.

**Whole home (best):** in the router's admin page set the DHCP **DNS server** to `<pi-ip>`.
Many ISP routers (including Jio's, and the JioHome app) don't offer this setting. Then set it per device:

**TV (Google TV / Android TV, e.g. TCL):** Settings → Network & Internet → your network → **IP settings: Static** → keep the IP, gateway `<router-ip>`, prefix `24`, **DNS 1 and DNS 2 both `<pi-ip>`** (remove the preset `8.8.4.4`), then restart the TV.

**Anywhere with Tailscale:** Tailscale admin → **DNS** → Add nameserver → Custom → `<ts-ip>` → turn on **Override DNS servers**. Pi-hole must also accept queries from Tailscale:

```bash
sudo pihole-FTL --config dns.listeningMode ALL
```
This is safe only because Pi-hole is not reachable from the internet. Never forward port 53.

✅ **Check:** the dashboard's **Ad blocker** card shows *devices protected* above 0.

**What it can and can't block:** it stops app, website and smart-TV ads and trackers. It **cannot** block YouTube, Netflix, Prime or Hotstar video ads, because those come from the same servers as the video.

> **Jio and IPv6:** devices that also get IPv6 DNS from the router can bypass Pi-hole. If ads still appear after setting DNS, turn off IPv6 on the router or device.

---

## 10. Daily care

- **Shut down properly:** use the dashboard's **System → Shut down** (or `sudo shutdown now`), wait for the green light to stop, then unplug. To start again, unplug and replug power.
- **Heat:** keep the box ventilated top and bottom. The dashboard warns at 70 °C, and the Pi slows itself at 80 °C.
- **Power warnings:** "under-voltage" on the dashboard means the power supply is too weak.
- **Back up what matters:** one disk is one copy. Keep important files somewhere else too.
- **Updates:** **System → Software updates** in the dashboard, or `sudo apt update && sudo apt full-upgrade -y`.

---

## Problems we actually hit

| Problem | Cause | Fix |
|---|---|---|
| `ssh: Could not resolve hostname` | Windows can't see `.local` names | Use the IP from the router's device list |
| `Connection closed by ... port 22` | Password not typed within 2 minutes | Run again and type quickly, or set up an SSH key |
| Only the red light after replugging | The Pi was halted after `shutdown` | Unplug, wait 5 s, plug back in; reseat the SD card if needed |
| Laptop can't find the Pi | Laptop on a phone hotspot, not home Wi-Fi | Join the same network as the Pi |
| Same IP on `eth0` and `wlan0` | Fixed IP set on Wi-Fi earlier | Switch Wi-Fi back to automatic (step 3) |
| Phone app: *can't connect with username* | Wrong Samba password, or phone not on home Wi-Fi / Tailscale off | Reset with `sudo smbpasswd -a <user>`; check the network |
