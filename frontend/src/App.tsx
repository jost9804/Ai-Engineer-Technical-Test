import { useState } from 'react'

import { STAFF_ID, staffName } from './api/client'
import { CaseDetail } from './components/CaseDetail'
import { CaseQueue } from './components/CaseQueue'

export default function App() {
  const [selectedId, setSelectedId] = useState<number | null>(null)

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex h-14 shrink-0 items-center justify-between bg-navy px-5 text-white">
        <p className="text-[15px] font-semibold tracking-tight">Fee refund requests</p>
        <p className="text-sm text-white/70">Signed in as {staffName(STAFF_ID)}</p>
      </header>

      <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,1fr)] lg:grid-cols-[380px_1fr]">
        <aside
          className={`relative min-h-0 overflow-y-auto border-r border-navy/10 ${selectedId !== null ? 'hidden lg:block' : ''}`}
        >
          <CaseQueue selectedId={selectedId} onSelect={setSelectedId} />
        </aside>

        <main
          className={`relative min-h-0 overflow-y-auto bg-white ${selectedId === null ? 'hidden lg:block' : ''}`}
        >
          {selectedId === null ? (
            <div className="grid h-full place-items-center p-10 text-center text-muted">
              <p className="max-w-xs">
                Pick a request on the left. The assistant checks the account and suggests what to
                do; you make the call.
              </p>
            </div>
          ) : (
            <CaseDetail key={selectedId} caseId={selectedId} onBack={() => setSelectedId(null)} />
          )}
        </main>
      </div>
    </div>
  )
}
