"""수에 붙은 단위의 꼴 — "2.5 mL"의 2.5가 조항 번호가 아니라 값임을 가린다. Word 읽기(app/word/clauses.py)와 링크 이름표(link_labels.py)가 같은 것을 쓴다. 순수 — stdlib만."""

import re

_OPERATOR = r"[~±×xX*/=<>≤≥–-]\s*\d|\(\s*[±~]|\([wv]/[wv]\)"
UNIT_RE = re.compile(  # 뒤에 한글이 바로 붙어도 단위다("mL를")
    r"(?:m[lLgmMVAS]|cm|nm|kg|ng|[µμu][LgmMS]|㎖|㎎|㎏|㎜|㎝|m?bar|psig?|[kM]?Pa|℃|℉|°\s?[CF]?|%|％|pp[mb]|CFU|EU(?=/)|cP|k[VW]|k?Hz|rpm|RPM|mins?|minutes?|secs?|seconds?"
    r"|hours?|hrs?|days?|weeks?|months?|years?|times?|cycles?|Abs|m?mol)(?![A-Za-z])|" + _OPERATOR
)
JOSA = r"을|를|로|으로|씩|간|마다|동안|이상|이하|미만|초과|이내|까지|부터|에서|보다|정도|당"
WEAK_UNITS = r"(?:[LgmVAWMNhs](?![A-Za-z])|배|회|분|초|시간|일|주|개월|년|개|명|도|톤|리터|그램|미터)"
WEAK_UNIT_RE = re.compile(rf"{WEAK_UNITS}(?:(?![A-Za-z가-힣])|(?={JOSA}))")  # "6.1 일 점검"은 제목이다
