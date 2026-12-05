import { Component } from "react";
import { Button } from "./ui";

/** Keeps a crash in one screen from blanking the whole app. */
export class ErrorBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidUpdate(prev) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="flex max-w-2xl flex-col items-start gap-3 px-6 py-10">
        <p className="text-lead font-medium">Esta tela encontrou um erro</p>
        <p className="text-body text-ink-2">Seus dados estão salvos. Recarregue a tela; se o erro voltar, ele está no log do navegador.</p>
        <pre className="max-w-full overflow-auto rounded-control border border-rule bg-surface p-2 font-mono text-label text-bad">{String(this.state.error?.message || this.state.error)}</pre>
        <Button onClick={() => this.setState({ error: null })}>Tentar de novo</Button>
      </div>
    );
  }
}
