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
        <main style={{ maxWidth: 640, margin: '64px auto', padding: 24, fontFamily: 'sans-serif' }}>
          <h1>Something went wrong</h1>
          <p>{this.state.message}</p>
          <button
            type="button"
            onClick={() => {
              window.location.href = '/'
            }}
          >
            Return to Home
          </button>
        </main>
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
