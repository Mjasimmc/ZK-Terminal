import { createRoot } from 'react-dom/client'
import { AttendanceOverview } from './features/attendance/AttendanceOverview'
import './styles/main.scss'

createRoot(document.getElementById('root')!).render(<AttendanceOverview />)
