import type { ReactNode } from 'react';

/** One numbered step on the connected rail that runs down the studio. */
export function FlowStep({
  n,
  title,
  subtitle,
  actions,
  last = false,
  children,
}: {
  n: string;
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  last?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="flow-step">
      <div className="flow-rail">
        <span className="flow-dot">{n}</span>
        {!last && <span className="flow-line" />}
      </div>
      <section className="flow-card">
        <div className="flow-head">
          <div>
            <h3>{title}</h3>
            {subtitle && <p>{subtitle}</p>}
          </div>
          {actions}
        </div>
        {children}
      </section>
    </div>
  );
}
