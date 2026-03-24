import {
  TextField,
  MenuItem,
  FormControl,
  FormHelperText,
  type TextFieldProps,
} from '@mui/material';

export interface SelectOption {
  label: string;
  value: string | number;
}

export type FormFieldProps = Omit<TextFieldProps, 'error'> & {
  /** Validation error message */
  error?: string;
  /** Options for select fields */
  options?: SelectOption[];
  /** Explicit id for label association (falls back to name prop) */
  id?: string;
};

export function FormField({
  error,
  options,
  helperText,
  select,
  id,
  ...rest
}: FormFieldProps) {
  const isSelect = select ?? (options != null && options.length > 0);
  const fieldId = id ?? (typeof rest.name === 'string' ? rest.name : undefined);

  return (
    <FormControl fullWidth error={!!error} sx={{ mb: 2 }}>
      <TextField
        {...rest}
        id={fieldId}
        select={isSelect}
        error={!!error}
        helperText={error ?? helperText}
        size="small"
      >
        {isSelect &&
          options?.map((opt) => (
            <MenuItem key={opt.value} value={opt.value}>
              {opt.label}
            </MenuItem>
          ))}
      </TextField>
      {/* Extra helper text when both error and helperText exist */}
      {error && helperText && (
        <FormHelperText error={false}>{helperText}</FormHelperText>
      )}
    </FormControl>
  );
}
