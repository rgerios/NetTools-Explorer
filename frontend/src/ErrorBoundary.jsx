import React from 'react';
import { BTN, CARD } from './ui';

/** A defect in one screen must not leave the whole page blank. */
export class ErrorBoundary extends React.Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className={`${CARD} p-8 text-center space-y-3`}>
        <p className="text-sm font-semibold text-slate-900 dark:text-slate-50">Esta tela não pôde ser mostrada.</p>
        <p className="text-xs text-slate-500 dark:text-slate-400">As outras continuam funcionando pelo menu.</p>
        <button onClick={() => this.setState({ failed: false })} className={BTN.primary}>Tentar de novo</button>
      </div>
    );
  }
}
