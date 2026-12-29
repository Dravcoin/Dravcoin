# Dravcoin Core

**Dravcoin (DRVC)** is a proof-of-work coin built on the model of Bitcoin, with its own blockchain. Dravcoin Core is the full node and wallet with a graphical interface.

Website: <https://dravcoin.com> · Web wallet: <https://wallet.dravcoin.com> · Explorer: <https://dravcoin.com/explorer>

> **Beta.** The software is new and has not been independently audited. The coin has no price and nothing here is an offer to sell or a promise of income.

## Download

Get `DravcoinCore.exe` for Windows from [Releases](../../releases). Compare its SHA-256 with the one published in the release notes:

```
certutil -hashfile DravcoinCore.exe SHA256
```

The program is not code-signed, so Windows SmartScreen or an antivirus may warn about it.

## Run from source

Python 3.10 or newer with Tkinter. No third-party packages are needed.

```
python src/wallet.py          # wallet with graphical interface
python src/node.py --no-mine  # node without interface
```

Set the environment variable `DRAVCOIN_TEST=1` to use a separate test network.

## Build for Windows

Run `build-windows.bat`. It installs PyInstaller and Pillow and creates `DravcoinCore.exe`.

## Rules

See [doc/rules.md](doc/rules.md). 21,000,000 coins maximum, no premine, 10-minute blocks, double SHA-256.

## Security

Never share your 12 words or password. Please report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## По-русски

Dravcoin Core — это полный узел и кошелёк монеты Dravcoin (DRVC). Программу для Windows берите в разделе [Releases](../../releases). Описание монеты: <https://dravcoin.com/about>.

## License

[MIT](LICENSE)
