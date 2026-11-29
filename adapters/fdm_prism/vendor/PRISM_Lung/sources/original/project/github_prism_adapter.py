"""Unmodified Brett-Kennedy PrismRules adapted to this project's Rule protocol.

Only representation, diagnostics and the upstream single-class input failure
are handled here. Candidate search, prefix choice, removal and order stay upstream.
"""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import numpy as np
import pandas as pd
from prism import Rule
from third_party.prism_rules.prism_rules import PrismRules

VENDOR = Path(__file__).resolve().parent / 'third_party/prism_rules'
COMMIT = '43ba1c7e352118629b73ba41f17a286dc07e67e0'
SOURCE_SHA256 = '4b5f9a3db72de0aebb7b3de0bed8a595753b5eb32a8d243574d9cef6331b0aac'


def source_information():
    """Fail explicitly if the pinned third-party bytes or recorded revision change."""
    info = json.loads((VENDOR / 'SOURCE.json').read_text())
    actual = hashlib.sha256((VENDOR / 'prism_rules.py').read_bytes()).hexdigest()
    if actual != SOURCE_SHA256 or info['source_sha256'] != actual or info['commit'] != COMMIT:
        raise ValueError('GitHub PRISM source does not match the pinned commit/SHA-256')
    return info


def plain(value):
    """JSON-safe upstream numpy values, without changing condition semantics."""
    if isinstance(value, np.generic): return value.item()
    if isinstance(value, dict): return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [plain(v) for v in value]
    return value


class GitHubPRISM:
    def __init__(self, min_coverage=10, min_prob=.75):
        from config import Config
        Config(github_min_coverage=min_coverage, github_min_prob=min_prob)
        self.min_coverage, self.min_prob = min_coverage, min_prob
        self.rules, self.unresolved, self.stop_reasons, self.candidate_statistics = [], {}, {}, {}
        self.rule_details, self.details = [], {}
        self.upstream = None
        self.columns, self.token_mappings = [], {}
        source_information()

    def encode(self, X):
        """Bijection for numeric bins; nominal strings keep identity, including unseen values."""
        if list(X.columns) != self.columns or X.isna().any().any():
            raise ValueError('GitHub adapter requires complete aligned feature schema')
        out = pd.DataFrame(index=X.index)
        for name in self.columns:
            mapping = self.token_mappings[name]
            if mapping['kind'] == 'numeric_global_bin':
                lookup = {entry['value']: entry['token'] for entry in mapping['values']}
                out[name] = X[name].map(lookup)
                if out[name].isna().any():
                    raise ValueError(f'Unknown global bin ID in {name}')
            else:
                out[name] = X[name].astype(str)
        if len(out) != len(X) or out.isna().any().any():
            raise ValueError('GitHub token conversion lost rows or values')
        return out

    def _translate_rules(self, X, y):
        """Iterate upstream dictionaries/lists in generation order; replay only for statistics."""
        labels = y.astype(str).to_numpy()
        for target_code, raw_rules in self.upstream.predict_dict.items():
            label = str(self.upstream.int_to_values_map[self.target_column][target_code])
            remaining = np.ones(len(X), dtype=bool)
            original_target_count = int((labels == label).sum())
            for class_rule_index, terms in enumerate(raw_rules):
                conditions, term_records = [], []
                for feature, token, probability, frequency in terms:
                    mapping = self.token_mappings[feature]
                    if mapping['kind'] == 'numeric_global_bin':
                        reverse = {entry['token']: entry['value'] for entry in mapping['values']}
                        value = reverse[token]
                    else:
                        value = str(token)
                    conditions.append((feature, value))
                    term_records.append({'feature': feature, 'token': token, 'value': value,
                                         'probability': probability, 'positive_frequency': frequency,
                                         'scope': 'remaining rows of this class, filtered by this rule prefix'})
                temporary = Rule(tuple(conditions), label)
                full_hits = temporary.matches(X)
                hits = remaining & full_hits
                positive_count = int((hits & (labels == label)).sum())
                rule = Rule(tuple(conditions), label, positive_count)
                if terms:
                    if positive_count != int(terms[-1][3]):
                        raise ValueError('Translated support differs from upstream residual positive frequency')
                    if not np.isclose(positive_count / int(hits.sum()), terms[-1][2]):
                        raise ValueError('Translated probability differs from upstream residual probability')
                self.rules.append(rule)
                self.rule_details.append(plain({
                    'local_rule_id': len(self.rules)-1, 'class_rule_index': class_rule_index,
                    'class': label, 'upstream_class_code': target_code, 'upstream_terms': terms,
                    'terms': term_records,
                    'remaining_rows_before_rule': int(remaining.sum()),
                    'remaining_target_positives_before_rule': int((remaining & (labels == label)).sum()),
                    'residual_matching_rows': int(hits.sum()), 'residual_positive_support': positive_count,
                    'residual_probability': positive_count / int(hits.sum()) if hits.any() else None,
                    'coverage_of_remaining_target_positives': positive_count / int((remaining & (labels == label)).sum()),
                    'coverage_of_original_target_positives': positive_count / original_target_count,
                    'full_local_matching_rows': int(full_hits.sum()),
                    'full_local_positive_support': int((full_hits & (labels == label)).sum()),
                    'full_local_probability': float((labels[full_hits] == label).mean()) if full_hits.any() else None,
                    'statistics_note': 'upstream term frequency counts target positives in residual conjunction; not full-local support'}))
                remaining[hits] = False  # Upstream removes all matching rows, including negatives.
            positives_left = int((remaining & (labels == label)).sum())
            if positives_left:
                self.unresolved[label] = positives_left

    def fit(self, X, y, numeric_bin_counts=None):
        """Fit on globally discretized client training rows, never raw/test values."""
        if len(X) == 0 or len(X) != len(y) or X.isna().any().any() or y.isna().any():
            raise ValueError('GitHub adapter requires aligned, nonempty, complete data')
        X, y = X.reset_index(drop=True), y.astype(str).reset_index(drop=True)
        self.columns = list(X.columns)
        numeric_bin_counts = numeric_bin_counts or {}
        missing_bin_schema = [c for c in X.select_dtypes(include='number') if c not in numeric_bin_counts]
        if missing_bin_schema:
            raise ValueError(f'Numeric inputs require global-bin counts: {missing_bin_schema}')
        self.rules, self.unresolved, self.rule_details = [], {}, []
        self.stop_reasons, self.candidate_statistics = {}, {}
        self.token_mappings = {}
        for name in self.columns:
            if name in numeric_bin_counts:
                self.token_mappings[name] = {'kind': 'numeric_global_bin', 'values': [
                    {'value': value, 'token': f'__global_bin_{value}__'}
                    for value in range(1, numeric_bin_counts[name]+1)]}
            else:
                self.token_mappings[name] = {'kind': 'nominal_identity', 'values': [
                    {'value': value, 'token': value} for value in X[name].astype(str).unique()]}
        encoded = self.encode(X)
        self.target_column = '__prism_target__'
        while self.target_column in encoded.columns: self.target_column += '_'
        training = encoded.copy()
        training[self.target_column] = y
        self.details = {'source': source_information(), 'parameters': {
            'min_coverage': self.min_coverage, 'min_prob': self.min_prob, 'nbins': 3, 'verbose': 0},
            'nbins_note': 'upstream default retained but unused; every supplied column is nonnumeric',
            'token_mappings': self.token_mappings, 'input_rows': len(training),
            'input_feature_order': self.columns,
            'upstream_constant_features_removed': [c for c in self.columns if training[c].nunique() < 2],
            'upstream_diagnostic_limit': 'no candidate counts or stop reasons exposed; unresolved here replays residual target positives',
            'internal_bin_ranges': {}}
        if any(pd.api.types.is_numeric_dtype(training[c]) for c in training):
            raise ValueError('Numeric values reached upstream; internal rebinning must not occur')
        if y.nunique() == 1:
            # Unmodified upstream drops the constant target then raises KeyError.
            # Emit no fabricated rules; the shared inference handles fallback.
            self.upstream = None
            self.unresolved = {str(y.iloc[0]): len(y)}
            self.stop_reasons = {str(y.iloc[0]): {'reason': 'upstream_single_class_target_unsupported',
                                               'remaining_positive_count': len(y)}}
            self.details['training_status'] = 'skipped_single_class_target_would_be_dropped'
            self.details['upstream_stdout'] = ''
            self.details['rules'] = []
            return self
        self.upstream = PrismRules(min_coverage=self.min_coverage, min_prob=self.min_prob, verbose=0)
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            raw = self.upstream.get_prism_rules(training, self.target_column, display_stats=True)
        if self.upstream.bin_ranges:
            raise ValueError('Upstream unexpectedly performed internal discretization')
        # Confirm upstream coding preserves every supplied value and row, before its own constant-column removal.
        for name in training:
            actual = list(self.upstream.int_to_values_map[name].values())
            if actual != list(training[name].unique()):
                raise ValueError(f'Upstream values changed in {name}')
        self._translate_rules(X,y)
        for label in y.unique():
            if not any(rule.label == label for rule in self.rules):
                self.unresolved[str(label)] = int((y == label).sum())
        self.details.update(training_status='fit_unmodified_upstream', upstream_stdout=log.getvalue(),
            upstream_returned_rule_strings=plain(raw), upstream_predict_dict=plain(self.upstream.predict_dict),
            upstream_int_to_values_map=plain(self.upstream.int_to_values_map), rules=self.rule_details,
            internal_bin_ranges=plain(self.upstream.bin_ranges))
        return self
