import { Component, StrictMode, type ErrorInfo, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { AuthProvider } from './auth'

type ErrorBoundaryState = { hasError: boolean; message: string }

class AppErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false, message: '' }

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return {
      hasError: true,
      message: error instanceof Error ? error.message : 'Unexpected application error',
    }
  }

  componentDidCatch(_error: unknown, _info: ErrorInfo) {
    // Error is rendered in the fallback UI below.
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          style={{
            minHeight: '100vh',
            padding: '48px 20px',
            background: '#f8fafc',
            color: '#0f172a',
            fontFamily: 'system-ui, sans-serif',
          }}
        >
          <main
            style={{
              maxWidth: 640,
              margin: '0 auto',
              padding: 28,
              borderRadius: 18,
              border: '1px solid #e2e8f0',
              background: '#ffffff',
              boxShadow: '0 14px 40px rgba(15, 23, 42, 0.08)',
            }}
          >
            <h1 style={{ margin: '0 0 12px', fontSize: '1.75rem', color: '#0f172a' }}>
              Something went wrong
            </h1>
            <p style={{ margin: '0 0 20px', color: '#475569' }}>{this.state.message}</p>
            <button
              type="button"
              style={{
                padding: '10px 18px',
                border: 0,
                borderRadius: 999,
                background: '#c2410c',
                color: '#ffffff',
                fontWeight: 700,
                cursor: 'pointer',
              }}
              onClick={() => {
                window.location.href = '/'
              }}
            >
              Return to Home
            </button>
          </main>
        </div>
      )
    }
    return this.props.children
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppErrorBoundary>
      <AuthProvider>
        <App />
      </AuthProvider>
    </AppErrorBoundary>
  </StrictMode>,
)
