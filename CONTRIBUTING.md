# Contributing

Thanks for helping make Pi Home Server better. You can improve the **setup guide** (`docs/SETUP.md`: clearer steps, other routers, other Pi models) or the **dashboard** (`dashboard/`).

## Ground rules

- **No new dependencies.** The backend is the Python standard library; the frontend is plain HTML, CSS and JS. That is what makes it install in one command on any Pi.
- **Keep it small.** One backend file and one page. Add code only for what a home-server owner needs.
- **Every root command goes through sudoers.** If a feature needs root, add the exact command to `install.sh` and nothing wider.
- **Test new logic.** Parsers, path handling, auth and anything that writes to disk need a test in `tests/`.
- **Check it on a phone.** Use a 390 px wide window and confirm nothing overflows and every target is easy to tap.

## Getting started

```bash
git clone https://github.com/Heet6017/pi-home-server.git
cd pi-home-server/dashboard
python server.py --set-password
DASH_DEMO=1 DASH_DISK=./demo-data python server.py   # fake data, no system commands
python -m unittest discover tests
```

## Pull requests

1. Fork the repo and create a branch: `feature/short-name` or `fix/short-name`.
2. Make the change and run the tests.
3. Write a clear commit message: what changed and why.
4. Open a pull request and fill in the template. Add a screenshot for UI changes.

## Reporting bugs and ideas

Use the [issue templates](https://github.com/Heet6017/pi-home-server/issues/new/choose). For bugs include your Pi model, OS version (`cat /etc/os-release`) and what the dashboard showed.

**Security problems:** please don't open a public issue. See [SECURITY.md](SECURITY.md).

## Code of conduct

Be kind, assume good intent, and keep feedback about the code. Harassment of any kind is not tolerated.
