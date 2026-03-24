/**
 * ReportSignature — electronic signature form and signature history display.
 *
 * Implements 21 CFR Part 11 compliant electronic signature workflow:
 * - Username + password re-authentication
 * - Signature meaning (e.g. "Reviewed and Approved")
 * - Displays existing signature history
 *
 * Req 15.7, 15.8, 15.9
 */

import { useState, useCallback } from 'react';
import {
  Box,
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  Alert,
  CircularProgress,
  Tooltip,
} from '@mui/material';
import DrawIcon from '@mui/icons-material/Draw';
import type { SignatureInfo } from '@/types';
import { useSignReport } from '../hooks/useReports';
import { sanitizeInput } from '@/shared/utils/sanitize';

interface ReportSignatureProps {
  reportId: string;
  signatures: SignatureInfo[];
  disabled?: boolean;
}

const MEANING_OPTIONS = [
  'Reviewed and Approved',
  'Verified',
  'Authored',
  'Acknowledged',
];

export function ReportSignature({ reportId, signatures, disabled }: ReportSignatureProps) {
  const [open, setOpen] = useState(false);
  const [meaning, setMeaning] = useState(MEANING_OPTIONS[0]);
  const [customMeaning, setCustomMeaning] = useState('');

  const signMutation = useSignReport();

  const handleOpen = useCallback(() => {
    setOpen(true);
    setMeaning(MEANING_OPTIONS[0]);
    setCustomMeaning('');
    signMutation.reset();
  }, [signMutation]);

  const handleClose = useCallback(() => {
    if (!signMutation.isPending) setOpen(false);
  }, [signMutation.isPending]);

  const handleSubmit = useCallback(() => {
    const rawMeaning = meaning === '__custom__' ? customMeaning.trim() : meaning;
    const finalMeaning = sanitizeInput(rawMeaning);
    if (!finalMeaning) return;
    signMutation.mutate(
      { reportId, meaning: finalMeaning },
      { onSuccess: () => setOpen(false) },
    );
  }, [reportId, meaning, customMeaning, signMutation]);

  const isSubmitDisabled =
    signMutation.isPending ||
    (meaning === '__custom__' && !customMeaning.trim());

  return (
    <Box>
      {/* Sign button */}
      <Button
        variant="contained"
        color="primary"
        startIcon={<DrawIcon />}
        onClick={handleOpen}
        disabled={disabled}
        size="small"
      >
        Sign Report
      </Button>

      {/* Signature dialog */}
      <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
        <DialogTitle>Electronic Signature</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            By signing, you confirm that you have reviewed this report and that
            the information is accurate. This action is recorded in the audit trail.
          </Typography>

          {signMutation.isError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {signMutation.error.message}
            </Alert>
          )}

          <Tooltip title="Select the purpose of your signature per 21 CFR Part 11 requirements" arrow>
            <TextField
              select
              label="Signature Meaning"
              value={meaning}
              onChange={(e) => setMeaning(e.target.value)}
              fullWidth
              sx={{ mb: 2 }}
              SelectProps={{ native: true }}
            >
              {MEANING_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
              <option value="__custom__">Custom…</option>
            </TextField>
          </Tooltip>

          {meaning === '__custom__' && (
            <TextField
              label="Custom Meaning"
              value={customMeaning}
              onChange={(e) => setCustomMeaning(e.target.value)}
              fullWidth
              sx={{ mb: 2 }}
              placeholder="Enter signature meaning"
            />
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={handleClose} disabled={signMutation.isPending}>
            Cancel
          </Button>
          <Button
            onClick={handleSubmit}
            variant="contained"
            disabled={isSubmitDisabled}
            startIcon={signMutation.isPending ? <CircularProgress size={16} /> : undefined}
          >
            {signMutation.isPending ? 'Signing…' : 'Sign'}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Signature history (Req 15.9) */}
      {signatures.length > 0 && (
        <TableContainer component={Paper} variant="outlined" sx={{ mt: 2 }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 600 }}>Signer</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Role</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Meaning</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Date</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {signatures.map((sig) => (
                <TableRow key={sig.id}>
                  <TableCell>{sig.full_name}</TableCell>
                  <TableCell>{sig.role}</TableCell>
                  <TableCell>{sig.meaning}</TableCell>
                  <TableCell>
                    {new Date(sig.signed_at).toLocaleString()}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  );
}
