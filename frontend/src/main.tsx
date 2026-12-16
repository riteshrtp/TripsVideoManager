import React from 'react';
import ReactDOM from 'react-dom/client';
import { CssBaseline, ThemeProvider, createTheme } from '@mui/material';
import App from './App';
import './styles.css';
import './responsive.css';

const theme = createTheme({ palette: { mode: 'light', primary: { main: '#5b5ce2' }, secondary: { main: '#e88962' }, background: { default: '#f7f8fa', paper: '#fff' }, success: { main: '#258b72' }, warning: { main: '#d58b3c' }, error: { main: '#d65e63' }, text: { primary: '#1e2430', secondary: '#858c9a' } }, typography: { fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif', h4: { fontWeight: 700, letterSpacing: '-.04em' }, h5: { fontWeight: 700, letterSpacing: '-.03em' }, h6: { fontWeight: 700, letterSpacing: '-.02em' }, button: { textTransform: 'none', fontWeight: 650 } }, shape: { borderRadius: 14 }, components: { MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } }, MuiButton: { defaultProps: { disableElevation: true } } } });

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><ThemeProvider theme={theme}><CssBaseline/><App/></ThemeProvider></React.StrictMode>);
