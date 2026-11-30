# Security policy

## Reporting a vulnerability

Please report security problems **privately** through GitHub:
**Security → Report a vulnerability** on this repository.

Include what you found, how to reproduce it, and what an attacker could do. You will get a reply within 7 days. Please give a reasonable time for a fix before sharing details publicly.

## Supported versions

Only the latest version on `main` gets security fixes. Update with:

```bash
cd pi-home-server && git pull && cd dashboard && bash install.sh
```

## Safe deployment

- Do **not** forward the dashboard port (8080) or Samba (445) to the internet. Use [Tailscale](https://tailscale.com) for remote access; its traffic is end-to-end encrypted.
- Use a strong dashboard password: `cd /opt/pi-dashboard && python3 server.py --set-password`.
- The dashboard runs as your user. Its root access is limited to the exact commands listed in `/etc/sudoers.d/pi-dashboard`.
