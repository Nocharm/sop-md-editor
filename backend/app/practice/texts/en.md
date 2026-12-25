---
doc_no: "SOP-PRACTICE"
title: "Balance Check (Practice)"
type: SOP
lang: en
rev: "1.0"
dept: ""
---

# Purpose {#b-pur1}

This document describes how to check the laboratory balances. {#b-pur2}

# Scope {#b-scp1}

It applies to the 4 analytical balances of the Quality Control team. {#b-scp2}

# Responsibilities {#b-res1}

{#b-res2}
| Role | Task |
|---|---|
| User | Check the balance and keep the record |
| Balance owner | Look after the weights and handle faults |

# General Requirements {#b-gen1}

Only people trained on the balance do the check. {#b-gen2}

# Procedures {#b-pro1}

## Preparation {#b-rdy1}

Turn on the balance and let it warm up for 30 minutes. {#b-rdy2}

Clean the pan. {#b-rdy3}

## Zero check {#b-zer1}

Check that the empty pan reads 0.0000 g. {#b-zer2}

## Weight check {#b-wgt1}

Weigh the 100 g weight three times. {#b-wgt2}

If the error is more than 0.1 g, follow [5.4](#b-out1). {#b-wgt3}

## Balance outside the limit {#b-out1}

{#b-out2}
```mermaid
flowchart TD
    n1(["Error over 0.1 g"])
    n2["Weigh again"]
    n3{"Within the limit?"}
    n4["Use"]
    n5["Do-not-use label"]
    n1 --> n2
    n2 --> n3
    n3 -->|"Yes"| n4
    n3 -->|"No"| n5
```

Tell the balance owner about any balance with a do-not-use label. {#b-out3}
