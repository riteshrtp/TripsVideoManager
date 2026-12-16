import React, { useEffect, useMemo, useState } from 'react';
import ReactDOM from 'react-dom/client';
import { CssBaseline, ThemeProvider, createTheme } from '@mui/material';
import App from './App';
import './styles.css';
import './responsive.css';

type ThemeMode = 'light' | 'dark';

function createAppTheme(mode: ThemeMode) {
  const dark = mode === 'dark';
  return createTheme({
    palette: {
      mode,
      primary: { main: dark ? '#a2a4ff' : '#5b5ce2', contrastText: dark ? '#171827' : '#ffffff' },
      secondary: { main: dark ? '#f0a07d' : '#e88962' },
      background: { default: dark ? '#11131a' : '#f5f6fb', paper: dark ? '#191c25' : '#ffffff' },
      success: { main: dark ? '#85d2b9' : '#258b72' },
      warning: { main: dark ? '#f0b56e' : '#d58b3c' },
      error: { main: dark ? '#f08188' : '#d65e63' },
      text: { primary: dark ? '#f1f2f8' : '#202336', secondary: dark ? '#b0b5c4' : '#747b8f' },
      divider: dark ? '#303542' : '#e7e9f1',
    },
    typography: {
      fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      h4: { fontWeight: 700, letterSpacing: '-.04em' },
      h5: { fontWeight: 700, letterSpacing: '-.03em' },
      h6: { fontWeight: 700, letterSpacing: '-.02em' },
      button: { textTransform: 'none', fontWeight: 650 },
    },
    shape: { borderRadius: 14 },
    components: {
      MuiCssBaseline: { styleOverrides: { body: { backgroundColor: dark ? '#11131a' : '#f5f6fb', transition: 'background-color .2s ease, color .2s ease' } } },
      MuiPaper: { styleOverrides: { root: { backgroundImage: 'none' } } },
      MuiButton: { defaultProps: { disableElevation: true }, styleOverrides: { root: { borderRadius: 10 } } },
      MuiOutlinedInput: { styleOverrides: { root: { borderRadius: 10 } } },
      MuiMenu: { styleOverrides: { paper: { border: `1px solid ${dark ? '#303542' : '#e7e9f1'}`, boxShadow: dark ? '0 16px 40px rgba(0,0,0,.35)' : '0 16px 40px rgba(31,37,68,.12)' } } },
    },
  });
}

function RootApp() {
  const [mode, setMode] = useState<ThemeMode>(() => localStorage.getItem('tvmTheme') === 'dark' ? 'dark' : 'light');
  const theme = useMemo(() => createAppTheme(mode), [mode]);

  useEffect(() => {
    document.documentElement.dataset.theme = mode;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', mode === 'dark' ? '#11131a' : '#f5f6fb');
    localStorage.setItem('tvmTheme', mode);
  }, [mode]);

  return <ThemeProvider theme={theme}><CssBaseline/><App onThemeChange={setMode}/></ThemeProvider>;
}

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><RootApp/></React.StrictMode>);
