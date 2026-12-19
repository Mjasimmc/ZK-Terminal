import { createRoot } from 'react-dom/client'
import { AttendanceOverview } from './features/attendance/AttendanceOverview'
import './styles/main.scss'
import './styles/hr.scss'

createRoot(document.getElementById('root')!).render(<AttendanceOverview />)
