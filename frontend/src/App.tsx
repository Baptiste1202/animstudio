import { useQuery } from "@tanstack/react-query";
import { NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import GpuQueue from "./components/GpuQueue";
import CharactersPage from "./pages/CharactersPage";
import ProjectPage from "./pages/ProjectPage";
import PlacesPage from "./pages/PlacesPage";
import ProjectsPage from "./pages/ProjectsPage";
import NewsPage from "./pages/NewsPage";
import IdeasPage from "./pages/IdeasPage";
import SeriesPage from "./pages/SeriesPage";
import SettingsPage from "./pages/SettingsPage";
import StylesPage from "./pages/StylesPage";

export default function App() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">AnimStudio</span>
        <nav>
          <NavLink to="/" end>Projets</NavLink>
          <NavLink to="/serie">Série</NavLink>
          <NavLink to="/idees">Idées</NavLink>
          <NavLink to="/actualite">Actualité</NavLink>
          <NavLink to="/personnages">Personnages</NavLink>
          <NavLink to="/lieux">Lieux</NavLink>
          <NavLink to="/styles">Styles</NavLink>
          <NavLink to="/parametres">Paramètres</NavLink>
        </nav>
        {settings.data?.mock && (
          <span className="badge badge-warn" title="Rien n'est généré : réponses d'exemple pour tester l'interface">
            Mode simulation</span>
        )}
      </header>
      <main>
        <Routes>
          <Route path="/" element={<ProjectsPage />} />
          <Route path="/projets/:id" element={<ProjectPage />} />
          <Route path="/serie" element={<SeriesPage />} />
          <Route path="/idees" element={<IdeasPage />} />
          <Route path="/actualite" element={<NewsPage />} />
          <Route path="/personnages" element={<CharactersPage />} />
          <Route path="/lieux" element={<PlacesPage />} />
          <Route path="/styles" element={<StylesPage />} />
          <Route path="/parametres" element={<SettingsPage />} />
          <Route path="*" element={<p>Page introuvable.</p>} />
        </Routes>
      </main>
      <GpuQueue />
    </div>
  );
}
