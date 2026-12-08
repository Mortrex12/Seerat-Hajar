import { Link, Navigate, Route, Routes } from 'react-router-dom'
import StoryPage from './pages/StoryPage'

export default function App() {
  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand"><img src="/favicon.svg" alt="" />سيرة هجر</Link>
        <span className="tagline">حكايات الأحساء كما يرويها كبار السن، على أماكنها</span>
      </header>
      <Routes>
        <Route path="/" element={<StoryPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  )
}
