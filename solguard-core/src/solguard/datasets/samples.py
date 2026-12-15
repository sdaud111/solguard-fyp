"""Keeps embedded benchmark source text and its line annotations together."""

import logging
from pathlib import Path

from solguard.schemas import ContractMetadata

log = logging.getLogger(__name__)
INLINE_SAMPLES: list[dict] = [
    {
        "id": "inline/reentrancy_dao",
        "source": "SWC registry sample",
        "swc": "SWC-107",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Classic DAO re-entrancy pattern",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract EtherStore {
    mapping(address => uint256) public balances;

    function deposit() public payable {
        balances[msg.sender] += msg.value;
    }

    function withdraw(uint256 _amount) public {
        require(balances[msg.sender] >= _amount);
        (bool success, ) = msg.sender.call.value(_amount)("");
        require(success);
        balances[msg.sender] -= _amount;   // state update AFTER external call
    }
}
""",
    },
    {
        "id": "inline/integer_overflow",
        "source": "SWC-101 sample",
        "swc": "SWC-101",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Token transfer with unchecked underflow",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract TokenSale {
    mapping(address => uint256) public numTokens;
    uint256 public PRICE_PER_TOKEN = 1 ether;

    function buyTokens(uint256 numTokensToBuy) public payable {
        require(msg.value == numTokensToBuy * PRICE_PER_TOKEN);
        numTokens[msg.sender] += numTokensToBuy;
    }

    function sellTokens(uint256 numTokensToSell) public {
        require(numTokens[msg.sender] >= numTokensToSell);
        uint256 valueToTransfer = numTokensToSell * PRICE_PER_TOKEN;
        numTokens[msg.sender] -= numTokensToSell;  // could underflow < 0.8
        msg.sender.transfer(valueToTransfer);
    }
}
""",
    },
    {
        "id": "inline/unchecked_call",
        "source": "SWC-104 sample",
        "swc": "SWC-104",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Return value of low-level call not checked",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract Lotto {
    bool public paidOut = false;
    address public winner;
    uint256 public pot;

    function sendToWinner() public {
        require(!paidOut);
        winner.call.value(pot)("");   // return value ignored
        paidOut = true;
    }
}
""",
    },
    {
        "id": "inline/suicidal",
        "source": "SWC-106 sample",
        "swc": "SWC-106",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Unprotected selfdestruct",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract Suicidal {
    function kill() public {
        selfdestruct(msg.sender);   // no access control
    }
}
""",
    },
    {
        "id": "inline/dos_gas",
        "source": "SWC-128 sample",
        "swc": "SWC-128",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Unbounded loop – DoS via block gas limit",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract RefundAll {
    address[] public investors;

    function refundAll() public {
        for (uint256 i = 0; i < investors.length; i++) {
            investors[i].transfer(1 ether);  // unbounded loop
        }
    }
}
""",
    },
    {
        "id": "inline/bad_randomness",
        "source": "SWC-120 sample",
        "swc": "SWC-120",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Weak randomness via block hash",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract Lottery {
    function rand() public view returns (uint256) {
        return uint256(blockhash(block.number - 1)) % 10;
    }
}
""",
    },
    {
        "id": "inline/locked_ether",
        "source": "SWC-113 sample",
        "swc": "SWC-113",
        "pragma": "^0.4.15",
        "label": 1,
        "notes": "Contract accepts ether but has no withdrawal",
        "code": """\
// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.4.15;

contract LockBox {
    constructor() public payable {}
    // No withdraw function – ether locked forever
}
""",
    },
    {
        "id": "inline/safe_contract",
        "source": "SWC registry - safe sample",
        "swc": "",
        "pragma": "^0.4.24",
        "label": 0,
        "notes": "Safe contract with mutex guard - used as a negative example",
        "code": """\
// SPDX-License-Identifier: MIT
pragma solidity ^0.4.24;

contract SafeVault {
    mapping(address => uint256) private balances;
    bool private _locked;

    modifier nonReentrant() {
        require(!_locked);
        _locked = true;
        _;
        _locked = false;
    }

    function deposit() public payable {
        balances[msg.sender] += msg.value;
    }

    function withdraw(uint256 amount) public nonReentrant {
        require(balances[msg.sender] >= amount);
        balances[msg.sender] -= amount;
        msg.sender.transfer(amount);
    }
}
""",
    },
]


_INLINE_VULN_LINES: dict[str, list[int]] = {
    "inline/reentrancy_dao": [13, 15],
    "inline/integer_overflow": [9, 10, 15, 16],
    "inline/unchecked_call": [9],
    "inline/suicidal": [6],
    "inline/dos_gas": [8, 9],
    "inline/bad_randomness": [6],
    "inline/locked_ether": [5],
    "inline/safe_contract": [],
}


def ingest_inline_samples(raw_dir: Path) -> list[ContractMetadata]:
    out_dir = raw_dir / "inline_samples"
    out_dir.mkdir(parents=True, exist_ok=True)
    records: list[ContractMetadata] = []

    for sample in INLINE_SAMPLES:
        slug = sample["id"].split("/")[-1]
        sol_path = out_dir / f"{slug}.sol"
        sol_path.write_text(sample["code"], encoding="utf-8")

        records.append(
            ContractMetadata(
                contract_id=sample["id"],
                file_path=str(sol_path.resolve()),
                dataset_source=sample["source"],
                compiler_version=sample["pragma"],
                label=sample["label"],
                vuln_classes=[sample["swc"]] if sample["swc"] else [],
                vuln_lines=_INLINE_VULN_LINES.get(sample["id"], []),
                notes=sample["notes"],
            )
        )

    log.info("Inline samples: %d contracts written to %s.", len(records), out_dir)
    return records
