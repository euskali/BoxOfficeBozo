import { Link } from 'react-router'
import SectionBar from '../components/SectionBar'

export default function NotFound() {
  return (
    <>
      <SectionBar>Error 404</SectionBar>
      <h1>404: Page not found</h1>
      <p>
        There&rsquo;s no page at this address. The link may be wrong, or the page may have moved.
      </p>
      <p>
        <Link to="/">Return to the home page</Link>
      </p>
    </>
  )
}
