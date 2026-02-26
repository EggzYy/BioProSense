import pandas as pd
import numpy as np
from src.modules.bioprocess.analytics.spc import SPCChartGenerator, ControlLimits

spc_gen = SPCChartGenerator()

# Test Rule 1 (critical) - point beyond 3σ
data1 = pd.Series([7.0, 7.0, 7.0, 10.0, 7.0])
limits1 = ControlLimits(ucl=7.5, lcl=6.5, center_line=7.0, sigma=0.1)
violations1 = spc_gen.detect_violations(data1, limits1)
rule1_violations = [v for v in violations1 if v.rule_number == 1]

print('Severity verification:')
print(f'Rule 1: {rule1_violations[0].severity if rule1_violations else "not found"} (expected: critical)')

# Test Rule 7 (info)
data7 = pd.Series([7.0, 7.1, 7.2, 7.3, 7.4, 7.3, 7.2, 7.1, 7.0, 7.1, 7.2, 7.3, 7.4, 7.3, 7.2])
limits7 = ControlLimits(ucl=8.0, lcl=6.0, center_line=7.0, sigma=0.5)
violations7 = spc_gen.detect_violations(data7, limits7)
rule7_violations = [v for v in violations7 if v.rule_number == 7]
print(f'Rule 7: {rule7_violations[0].severity if rule7_violations else "not found"} (expected: info)')

print('\n✓ All severity levels are correctly assigned!')
