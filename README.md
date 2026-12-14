# KOPI Chain V2

A Python-based UTXO blockchain prototype featuring Proof-of-Work (PoW), signed transactions, peer-to-peer (P2P) networking, chain synchronization, and a three-node local testnet.

> **Project status:** Experimental development and research prototype. Not intended for production use or real financial transactions.

## Overview

KOPI Chain V2 is an experimental blockchain implementation developed in Python. The project explores core blockchain components, including block validation, transaction verification, UTXO state management, mining, peer communication, and chain synchronization.

The repository also contains earlier Mini-blockchain components. Legacy applications are identified separately and should not be confused with the KOPI Chain V2 node implementation.

## Key Features

### KOPI Chain V2

- **Proof-of-Work:** Block header hashing and mining.
- **UTXO model:** Transaction input/output validation and state management.
- **Transaction security:** Public-key and signature validation.
- **Coinbase maturity:** Coinbase outputs require 100 blocks before spending.
- **P2P networking:** Peer communication and block/transaction relay.
- **Chain synchronization:** Header and block synchronization.
- **Fork choice and reorganization:** Chainwork-based fork selection and state reorganization.
- **Persistent storage:** Chain state saving and loading.
- **State replay:** Rebuild UTXO state from blockchain history.
- **CPU mining:** Local block mining through `CPUMinerV2`.

### Kopi Testnet

The local testnet runner starts three independent nodes:

| Node | Local address |
|---|---|
| node-a | 127.0.0.1:18444 |
| node-b | 127.0.0.1:18445 |
| node-c | 127.0.0.1:18446 |

Network ID: `kopi-testnet-1`

The testnet is intended for local development and testing. It is not a public production network.

### State Auditing

`audit_testnet_state.py` checks persisted testnet data, including chain consistency, UTXO replay, Coinbase metadata, reward accounting, and supply consistency.

### Automated Testing

The project uses `pytest` for unit, integration, networking, and security-related tests.

## Repository Structure

```text
Mini-blockchain/
├── src/                        # Blockchain V2 implementation
├── tests/                      # Automated tests
├── templates/                  # Legacy Flask web templates
├── docs/                       # Project documentation and archived material
├── data/                       # Local chain and testnet runtime data
├── archive/                    # Archived implementations
├── backups/                    # Development backups
├── app.py                      # Legacy Flask API
├── main.py                     # Earlier Flask application
├── cli_client.py               # Legacy CLI wallet client
├── run_testnet_v2.py            # Earlier local chain runner
├── run_testnet_genesis_v2.py    # KOPI V2 testnet genesis generator
├── run_kopi_testnet.py          # Three-node KOPI testnet runner
├── audit_testnet_state.py       # Testnet state audit
├── requirements.txt             # Python dependencies
└── README.md
```

## Installation

Clone the repository:

```bash
git clone https://github.com/rizkimaryanto7-creator/Mini-blockchain.git
cd Mini-blockchain
```

Switch to the development branch:

```bash
git checkout pow-v2
```

Create and activate a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Quick Start: KOPI Testnet V2

### 1. Generate the testnet genesis

```bash
python run_testnet_genesis_v2.py
```

This initializes the local testnet genesis configuration and chain.

### 2. Start the three-node testnet

```bash
python run_kopi_testnet.py
```

The runner starts three local nodes and establishes P2P connections.

### 3. Use the testnet CLI

Available commands in the interactive runner:

```text
status
mine
help
quit
```

- `status`: Display node heights and tip hashes.
- `mine`: Mine a block on node-a.
- `help`: Display available commands.
- `quit`: Shut down the testnet runner.

The testnet miner wallet is created locally and stored under the testnet data directory. Never publish its private key.

## Running Tests

Run the complete test suite:

```bash
python -m pytest -q
```

Run an individual test module:

```bash
python -m pytest -q tests/test_p2p_multiblock_tcp_v2.py
```

## Legacy Components

The repository includes earlier Mini-blockchain applications:

- `app.py`: Earlier Flask API.
- `main.py`: Earlier Flask application.
- `cli_client.py`: Earlier wallet and transaction client.
- `templates/`: Templates for the earlier web interface.

These components are separate from the current KOPI Chain V2 three-node testnet. They are retained as legacy project components and are not the recommended entry point for testing KOPI Chain V2.

## Security Notes

- This project is experimental and has not been independently audited for production deployment.
- Do not use real funds or valuable private keys.
- Do not commit private keys, wallet files, credentials, or local runtime data.
- Review configuration and network exposure before running nodes outside localhost.

## Development Roadmap

Potential areas for further development:

- Additional P2P abuse protection and resource limits.
- Expanded consensus and adversarial networking tests.
- Improved developer documentation.
- Dedicated wallet and explorer integration for KOPI Chain V2.
- Public testnet deployment after additional security and operational reviews.

## License and Commercial Use

KOPI Chain V2 uses a proprietary source-available licensing model.

**Copyright (c) 2026 RIZKI MARYANTO. All rights reserved.**

### Non-commercial use

Individuals may use covered project materials for personal learning, academic research, and non-commercial experimentation under `LICENSE`.

Individuals may copy, modify, and redistribute covered project materials free of charge for non-commercial purposes, subject to the conditions in `LICENSE`.

### Commercial use

Commercial use requires a separate written commercial license.

- Initial commercial license fee: **USD 1,000** for a 12-month active term.
- One organization and one commercial product.
- Perpetual commercial use rights for the licensed product after the initial fee is paid and the written agreement becomes effective.
- After the initial 12-month term, continued use does not require renewal.
- Official updates released during the active term are included.
- Renewal is optional and requires payment and written confirmation to receive subsequent official updates.
- Automatic renewal is not included.

See [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md) for the proposed commercial terms.

### Third-party software

Third-party components retain their respective licenses.

See [NOTICE.md](NOTICE.md) for currently identified dependencies and licensing information.

This project is source-available, not OSI-approved open source.

The licensing documents are drafts pending ownership, provenance, dependency, and legal review.

For licensing inquiries: rizkimaryanto7@gmail.com
