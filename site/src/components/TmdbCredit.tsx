import tmdbLogo from '../assets/logos/tmdb.svg'

/** TMDB's notice, word for word as its API terms require. */
export const TMDB_NOTICE = 'This website uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.'

/**
 * TMDB's logo and notice (its API Terms of Use, section 3), wherever TMDB content shows. The logo
 * stays small: the terms want it less prominent than the site's own name.
 */
export default function TmdbCredit() {
  return (
    <p className="text-small tmdb-credit">
      <a href="https://www.themoviedb.org/">
        <img src={tmdbLogo} alt="TMDB" width={92} height={12} />
      </a>{' '}
      {TMDB_NOTICE}
    </p>
  )
}
