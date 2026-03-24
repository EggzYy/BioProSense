"""Statistical Process Control (SPC) chart generator with Western Electric rules.

This module provides SPC chart generation with:
- Control limits calculation (UCL, LCL, center line)
- Western Electric rules violation detection
- Interactive Plotly chart generation
"""

from dataclasses import dataclass
from typing import Optional

import pandas as pd
import numpy as np
import plotly.graph_objects as go


@dataclass
class ControlLimits:
    """Control limits for SPC chart."""
    ucl: float  # Upper control limit
    lcl: float  # Lower control limit
    center_line: float  # Process mean
    sigma: float  # Process standard deviation


@dataclass
class SPCViolation:
    """Western Electric rule violation."""
    rule_number: int  # 1-8
    rule_description: str
    violation_indices: list[int]  # Indices in data array where violation occurs
    timestamps: list[str]
    severity: str  # 'critical', 'warning', 'info'


@dataclass
class SPCChartResult:
    """Complete SPC chart with violations."""
    figure: go.Figure  # Plotly figure object
    control_limits: ControlLimits
    violations: list[SPCViolation]
    data_points: int
    parameter_name: str
    batch_id: str


class SPCChartGenerator:
    """Statistical Process Control chart generator with Western Electric rules."""
    
    def __init__(self, audit_logger=None):
        """
        Initialize SPC generator with audit logger.
        
        Args:
            audit_logger: AuditLogger instance (optional for now)
        """
        self.audit_logger = audit_logger
    
    def calculate_control_limits(
        self,
        data: pd.Series,
        sigma_multiplier: float = 3.0
    ) -> ControlLimits:
        """
        Calculate UCL, LCL, and center line from data.
        
        Args:
            data: Time-series data
            sigma_multiplier: Number of standard deviations for limits (default 3.0)
        
        Returns:
            ControlLimits dataclass
        
        Raises:
            ValueError: If data is empty or sigma_multiplier is non-positive
        
        Preconditions:
            - data is non-empty pandas Series
            - sigma_multiplier > 0
        
        Postconditions:
            - Returns ControlLimits with ucl > center_line > lcl (if sigma > 0)
            - sigma >= 0
        """
        if len(data) == 0:
            raise ValueError("Data cannot be empty")
        
        if sigma_multiplier <= 0:
            raise ValueError("sigma_multiplier must be positive")
        
        # Remove NaN values for calculation
        clean_data = data.dropna()
        
        if len(clean_data) == 0:
            raise ValueError("Data contains only NaN values")
        
        # Calculate center line (mean) and sigma (standard deviation)
        center_line = float(clean_data.mean())
        sigma = float(clean_data.std())
        
        # Calculate control limits
        ucl = center_line + sigma_multiplier * sigma
        lcl = center_line - sigma_multiplier * sigma
        
        return ControlLimits(
            ucl=ucl,
            lcl=lcl,
            center_line=center_line,
            sigma=sigma
        )
    
    def detect_violations(
        self,
        data: pd.Series,
        limits: ControlLimits
    ) -> list[SPCViolation]:
        """
        Apply all 8 Western Electric rules to detect violations.
        
        Rules:
        1. One point beyond 3σ from center line (critical)
        2. Nine consecutive points on same side of center line (warning)
        3. Six consecutive points all increasing or decreasing (warning)
        4. Fourteen consecutive points alternating up and down (info)
        5. Two out of three consecutive points beyond 2σ (same side) (warning)
        6. Four out of five consecutive points beyond 1σ (same side) (warning)
        7. Fifteen consecutive points within 1σ of center line (info)
        8. Eight consecutive points beyond 1σ from center line (either side) (warning)
        
        Args:
            data: Time-series data
            limits: Control limits
        
        Returns:
            List of detected violations
        
        Preconditions:
            - data is non-empty pandas Series
            - limits is valid ControlLimits object
        
        Postconditions:
            - Returns list of SPCViolation objects
            - All violation indices are valid (within data range)
            - All rule numbers are in [1, 8]
            - All severities are in {'critical', 'warning', 'info'}
        """
        violations: list[SPCViolation] = []
        
        # Convert data to numpy array for easier indexing
        values = data.values
        n = len(values)
        
        # Get timestamps if available
        if isinstance(data.index, pd.DatetimeIndex):
            timestamps = [str(ts) for ts in data.index]
        else:
            timestamps = [str(i) for i in data.index]
        
        # Calculate sigma boundaries
        center = limits.center_line
        sigma = limits.sigma
        
        # Avoid division by zero for constant data
        if sigma == 0:
            return violations
        
        sigma_1 = sigma
        sigma_2 = 2 * sigma
        sigma_3 = 3 * sigma
        
        # Rule 1: One point beyond 3σ from center line (critical)
        for i in range(n):
            if not np.isnan(values[i]):
                if values[i] > center + sigma_3 or values[i] < center - sigma_3:
                    violations.append(SPCViolation(
                        rule_number=1,
                        rule_description="One point beyond 3σ from center line",
                        violation_indices=[i],
                        timestamps=[timestamps[i]],
                        severity='critical'
                    ))
        
        # Rule 2: Nine consecutive points on same side of center line (warning)
        for i in range(n - 8):
            window = values[i:i+9]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                if np.all(window > center) or np.all(window < center):
                    violations.append(SPCViolation(
                        rule_number=2,
                        rule_description="Nine consecutive points on same side of center line",
                        violation_indices=list(range(i, i+9)),
                        timestamps=timestamps[i:i+9],
                        severity='warning'
                    ))
        
        # Rule 3: Six consecutive points all increasing or decreasing (warning)
        for i in range(n - 5):
            window = values[i:i+6]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                # Check if monotonically increasing
                if np.all(np.diff(window) > 0):
                    violations.append(SPCViolation(
                        rule_number=3,
                        rule_description="Six consecutive points all increasing",
                        violation_indices=list(range(i, i+6)),
                        timestamps=timestamps[i:i+6],
                        severity='warning'
                    ))
                # Check if monotonically decreasing
                elif np.all(np.diff(window) < 0):
                    violations.append(SPCViolation(
                        rule_number=3,
                        rule_description="Six consecutive points all decreasing",
                        violation_indices=list(range(i, i+6)),
                        timestamps=timestamps[i:i+6],
                        severity='warning'
                    ))
        
        # Rule 4: Fourteen consecutive points alternating up and down (info)
        for i in range(n - 13):
            window = values[i:i+14]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                diffs = np.diff(window)
                # Check if alternating (all consecutive diffs have opposite signs)
                signs = np.sign(diffs)
                alternating = True
                for j in range(len(signs) - 1):
                    if signs[j] * signs[j+1] >= 0:  # Same sign or zero
                        alternating = False
                        break
                
                if alternating:
                    violations.append(SPCViolation(
                        rule_number=4,
                        rule_description="Fourteen consecutive points alternating up and down",
                        violation_indices=list(range(i, i+14)),
                        timestamps=timestamps[i:i+14],
                        severity='info'
                    ))
        
        # Rule 5: Two out of three consecutive points beyond 2σ (same side) (warning)
        for i in range(n - 2):
            window = values[i:i+3]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                # Check upper side
                beyond_upper_2sigma = window > center + sigma_2
                if np.sum(beyond_upper_2sigma) >= 2:
                    violations.append(SPCViolation(
                        rule_number=5,
                        rule_description="Two out of three consecutive points beyond 2σ (upper)",
                        violation_indices=list(range(i, i+3)),
                        timestamps=timestamps[i:i+3],
                        severity='warning'
                    ))
                # Check lower side
                beyond_lower_2sigma = window < center - sigma_2
                if np.sum(beyond_lower_2sigma) >= 2:
                    violations.append(SPCViolation(
                        rule_number=5,
                        rule_description="Two out of three consecutive points beyond 2σ (lower)",
                        violation_indices=list(range(i, i+3)),
                        timestamps=timestamps[i:i+3],
                        severity='warning'
                    ))
        
        # Rule 6: Four out of five consecutive points beyond 1σ (same side) (warning)
        for i in range(n - 4):
            window = values[i:i+5]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                # Check upper side
                beyond_upper_1sigma = window > center + sigma_1
                if np.sum(beyond_upper_1sigma) >= 4:
                    violations.append(SPCViolation(
                        rule_number=6,
                        rule_description="Four out of five consecutive points beyond 1σ (upper)",
                        violation_indices=list(range(i, i+5)),
                        timestamps=timestamps[i:i+5],
                        severity='warning'
                    ))
                # Check lower side
                beyond_lower_1sigma = window < center - sigma_1
                if np.sum(beyond_lower_1sigma) >= 4:
                    violations.append(SPCViolation(
                        rule_number=6,
                        rule_description="Four out of five consecutive points beyond 1σ (lower)",
                        violation_indices=list(range(i, i+5)),
                        timestamps=timestamps[i:i+5],
                        severity='warning'
                    ))
        
        # Rule 7: Fifteen consecutive points within 1σ of center line (info)
        for i in range(n - 14):
            window = values[i:i+15]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                within_1sigma = np.abs(window - center) <= sigma_1
                if np.all(within_1sigma):
                    violations.append(SPCViolation(
                        rule_number=7,
                        rule_description="Fifteen consecutive points within 1σ of center line",
                        violation_indices=list(range(i, i+15)),
                        timestamps=timestamps[i:i+15],
                        severity='info'
                    ))
        
        # Rule 8: Eight consecutive points beyond 1σ from center line (either side) (warning)
        for i in range(n - 7):
            window = values[i:i+8]
            # Skip if any NaN in window
            if not np.any(np.isnan(window)):
                beyond_1sigma = np.abs(window - center) > sigma_1
                if np.all(beyond_1sigma):
                    violations.append(SPCViolation(
                        rule_number=8,
                        rule_description="Eight consecutive points beyond 1σ from center line",
                        violation_indices=list(range(i, i+8)),
                        timestamps=timestamps[i:i+8],
                        severity='warning'
                    ))
        
        return violations
    
    def generate_chart(
        self,
        batch_id: str,
        parameter_name: str,
        data: pd.Series,
        reference_limits: Optional[ControlLimits] = None
    ) -> SPCChartResult:
        """
        Generate SPC chart with Western Electric rules applied.
        
        Args:
            batch_id: Batch identifier
            parameter_name: Process parameter (e.g., 'pH', 'DO')
            data: Time-indexed series of parameter values
            reference_limits: Optional pre-computed limits (else computed from data)
        
        Returns:
            SPCChartResult with Plotly figure and detected violations
        
        Raises:
            ValueError: If data is empty
        
        Preconditions:
            - data is non-empty pandas Series
            - batch_id is valid batch identifier
            - parameter_name is valid parameter name
        
        Postconditions:
            - Returns SPCChartResult with Plotly figure and violations
            - figure is valid Plotly Figure object with control limit lines
            - control_limits has valid ucl, lcl, center_line, sigma
            - violations list contains all detected Western Electric rule violations
            - Operation logged to audit trail (if audit_logger available)
        """
        if len(data) == 0:
            raise ValueError("Data cannot be empty")
        
        # Calculate or use provided control limits
        if reference_limits is None:
            limits = self.calculate_control_limits(data, sigma_multiplier=3.0)
        else:
            limits = reference_limits
        
        # Detect violations
        violations = self.detect_violations(data, limits)
        
        # Create Plotly figure
        fig = go.Figure()
        
        # Add main data trace
        fig.add_trace(go.Scatter(
            x=data.index,
            y=data.values,
            mode='lines+markers',
            name=parameter_name,
            line=dict(color='blue', width=2),
            marker=dict(size=6, color='blue')
        ))
        
        # Add center line
        fig.add_trace(go.Scatter(
            x=data.index,
            y=[limits.center_line] * len(data),
            mode='lines',
            name='Center Line',
            line=dict(color='green', width=2, dash='solid'),
            showlegend=True
        ))
        
        # Add UCL line
        fig.add_trace(go.Scatter(
            x=data.index,
            y=[limits.ucl] * len(data),
            mode='lines',
            name='UCL (3σ)',
            line=dict(color='red', width=2, dash='dash'),
            showlegend=True
        ))
        
        # Add LCL line
        fig.add_trace(go.Scatter(
            x=data.index,
            y=[limits.lcl] * len(data),
            mode='lines',
            name='LCL (3σ)',
            line=dict(color='red', width=2, dash='dash'),
            showlegend=True
        ))
        
        # Add violation markers with different colors based on severity
        severity_colors = {
            'critical': 'red',
            'warning': 'orange',
            'info': 'yellow'
        }
        
        # Group violations by severity for better visualization
        for severity in ['critical', 'warning', 'info']:
            severity_violations = [v for v in violations if v.severity == severity]
            if severity_violations:
                # Collect all violation indices for this severity
                violation_indices_set = set()
                for v in severity_violations:
                    violation_indices_set.update(v.violation_indices)
                
                # Get x and y values for violation markers
                violation_x = [data.index[i] for i in sorted(violation_indices_set)]
                violation_y = [data.values[i] for i in sorted(violation_indices_set)]
                
                # Add violation markers
                fig.add_trace(go.Scatter(
                    x=violation_x,
                    y=violation_y,
                    mode='markers',
                    name=f'{severity.capitalize()} Violations',
                    marker=dict(
                        size=12,
                        color=severity_colors[severity],
                        symbol='x',
                        line=dict(width=2)
                    ),
                    showlegend=True
                ))
        
        # Update layout
        fig.update_layout(
            title=f'SPC Chart: {parameter_name} (Batch: {batch_id})',
            xaxis_title='Time',
            yaxis_title=parameter_name,
            hovermode='x unified',
            template='plotly_white',
            showlegend=True,
            legend=dict(
                orientation="v",
                yanchor="top",
                y=1,
                xanchor="left",
                x=1.02
            )
        )
        
        # Log to audit trail if available
        if self.audit_logger:
            self.audit_logger.create_entry(
                action='spc_chart_generation',
                entity_type='batch',
                entity_id=batch_id,
                details={
                    'parameter_name': parameter_name,
                    'data_points': len(data),
                    'control_limits': {
                        'ucl': limits.ucl,
                        'lcl': limits.lcl,
                        'center_line': limits.center_line,
                        'sigma': limits.sigma
                    },
                    'violations_count': len(violations),
                    'violations': [
                        {
                            'rule_number': v.rule_number,
                            'severity': v.severity,
                            'description': v.rule_description
                        }
                        for v in violations
                    ]
                }
            )
        
        return SPCChartResult(
            figure=fig,
            control_limits=limits,
            violations=violations,
            data_points=len(data),
            parameter_name=parameter_name,
            batch_id=batch_id
        )
