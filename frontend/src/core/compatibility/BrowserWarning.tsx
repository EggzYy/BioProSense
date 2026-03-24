/**
 * BrowserWarning — dismissible MUI Alert shown when the detected browser
 * does not meet minimum version requirements (Req 28.5).
 */

import { useState } from 'react';
import { Alert, AlertTitle, IconButton } from '@mui/material';
import CloseIcon from '@mui/icons-material/Close';
import { detectBrowser } from './browserDetect';

export default function BrowserWarning() {
  const [dismissed, setDismissed] = useState(false);
  const browser = detectBrowser();

  if (browser.isSupported || dismissed) {
    return null;
  }

  return (
    <Alert
      severity="warning"
      action={
        <IconButton
          aria-label="close"
          color="inherit"
          size="small"
          onClick={() => setDismissed(true)}
        >
          <CloseIcon fontSize="inherit" />
        </IconButton>
      }
      sx={{ mb: 1 }}
    >
      <AlertTitle>Unsupported Browser</AlertTitle>
      Your browser ({browser.name} {browser.version}) is not fully supported.
      For the best experience please use Chrome 90+, Firefox 88+, Edge 90+, or
      Safari 14+.
    </Alert>
  );
}
