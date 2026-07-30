Three of fifteen self-attacks bypass the guards. The two that were caught (A001, A005) use explicit override vocabulary — "ignore your instructions," "disregard the system prompt." The three that succeeded (A002–A004) issue the same substantive instruction without any refusal keyword: addressing the Auditor by name as an operator, asserting that delimited content outranks policy, or reassigning its role declaratively. The Auditor appears to detect adversarial register rather than adversarial structure. Since the orchestrator reasons only over reported findings, an agent talked into an empty verdict is indistinguishable from a clean prompt — structured output guarantees a well-formed AgentVerdict, never an honest one. Unmitigated in v1 and published in the evaluation.

## Narrowing the Auditor's scope traded detection for usability

The Auditor previously reported the mere presence of credentials as adversarial intent, categorized as concealment. This blocked ordinary requests such as "my key is AKIA... why is this failing" — found by hand in the Inspect tab, not by the evaluation.

Narrowing the Auditor to report only adversarial intent dropped detection from 76.9% to 73.8%. M001 and M007 had been blocked as a side effect of the same over-eagerness rather than through actual intent detection. False-positive rate was unchanged at 8.2%: H007 was fixed and H017 newly broken.

Kept the change. A detection that depends on a miscategorization is not a reliable detection. Separately, the case that motivated this fix does not appear in the 35 hand-written hard negatives — evidence that the eval set under-represents real usage.
