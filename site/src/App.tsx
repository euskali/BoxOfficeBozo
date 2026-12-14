import { Route, Routes } from 'react-router'
import Layout from './components/Layout'
import About from './pages/About'
import BlankCheck from './pages/BlankCheck'
import Champions from './pages/Champions'
import Checks from './pages/Checks'
import Company from './pages/Company'
import Day from './pages/Day'
import Film from './pages/Film'
import Films from './pages/Films'
import Franchise from './pages/Franchise'
import Franchises from './pages/Franchises'
import Game from './pages/Game'
import Genre from './pages/Genre'
import Genres from './pages/Genres'
import Home from './pages/Home'
import Leaderboard from './pages/Leaderboard'
import Lists from './pages/Lists'
import NumberOnes from './pages/NumberOnes'
import NotFound from './pages/NotFound'
import People from './pages/People'
import Records from './pages/Records'
import Person from './pages/Person'
import Quiz from './pages/Quiz'
import Search from './pages/Search'
import Showdown from './pages/Showdown'
import Studio from './pages/Studio'
import Studios from './pages/Studios'
import Weekend from './pages/Weekend'
import Worldwide from './pages/Worldwide'

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="films" element={<Films />} />
        <Route path="film/:titleId" element={<Film />} />
        <Route path="leaderboard" element={<Leaderboard />} />
        <Route path="champions" element={<Champions />} />
        <Route path="records" element={<Records />} />
        <Route path="people" element={<People />} />
        <Route path="showdown" element={<Showdown />} />
        <Route path="person/:personId" element={<Person />} />
        <Route path="studios" element={<Studios />} />
        <Route path="studio/:studioId" element={<Studio />} />
        <Route path="company/:companyId" element={<Company />} />
        <Route path="genres" element={<Genres />} />
        <Route path="genre/:genreId" element={<Genre />} />
        <Route path="franchises" element={<Franchises />} />
        <Route path="franchise/:franchiseId" element={<Franchise />} />
        <Route path="weekend" element={<Weekend />} />
        <Route path="day" element={<Day />} />
        <Route path="search" element={<Search />} />
        <Route path="worldwide" element={<Worldwide />} />
        <Route path="lists" element={<Lists />} />
        <Route path="number-ones" element={<NumberOnes />} />
        <Route path="blankcheck" element={<BlankCheck />} />
        <Route path="game" element={<Game />} />
        <Route path="game/:titleId" element={<Game />} />
        <Route path="quiz" element={<Quiz />} />
        <Route path="about" element={<About />} />
        <Route path="about/checks" element={<Checks />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
