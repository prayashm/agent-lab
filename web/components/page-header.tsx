export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="border-b border-ink-700 px-8 py-5 flex items-center justify-between bg-ink-900/40">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle ? <div className="text-sm text-ink-400">{subtitle}</div> : null}
      </div>
      {actions ? <div className="flex gap-2">{actions}</div> : null}
    </div>
  );
}
