import { useState } from "react"
import { ChatComponent } from "./components/chatComponent"
import { Dashboard } from "./components/dashboard"
import { Simulation } from "./components/simulation"
import { Button } from "./components/ui/button"

const App = () => {
  const [showDashboard, setShowDashboard] = useState(false)
  const [openedDashboard, setOpenedDashboard] = useState(false)
  const [panel, setPanel] = useState<"dashboard" | "simulation">("dashboard")
  const toggleDashboard = () => {
    setOpenedDashboard(true)
    setShowDashboard(value => !value)
  }

  return (
    <main className="flex min-h-dvh flex-col bg-muted/40 lg:h-dvh lg:overflow-hidden">
      <div className={showDashboard ? "grid min-h-0 flex-1 lg:grid-cols-2 lg:overflow-hidden" : "min-h-0 flex-1 lg:overflow-hidden"}>
        <ChatComponent showDashboard={showDashboard} onToggleDashboard={toggleDashboard} />
        <div className={showDashboard ? "h-dvh min-h-0 min-w-0 border-t lg:h-full lg:border-t-0 lg:border-l" : "hidden"}>
          {openedDashboard && <div className="flex h-full flex-col">
            <nav aria-label="Monitoring panels" className="flex gap-2 border-b p-3">
              <Button variant={panel === "dashboard" ? "default" : "ghost"} aria-pressed={panel === "dashboard"}
                onClick={() => setPanel("dashboard")}>Dashboard</Button>
              <Button variant={panel === "simulation" ? "default" : "ghost"} aria-pressed={panel === "simulation"}
                onClick={() => setPanel("simulation")}>Simulation</Button>
            </nav>
            <div className="min-h-0 flex-1 overflow-y-auto">
              {panel === "dashboard" ? <Dashboard /> : <Simulation />}
            </div>
          </div>}
        </div>
      </div>
    </main>
  )
}
export default App
