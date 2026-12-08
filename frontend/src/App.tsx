import { useQuery } from "@tanstack/react-query";
import { NavLink, Route, Routes } from "react-router-dom";
import { api } from "./api";
import CharactersPage from "./pages/CharactersPage";
import CostsPage from "./pages/CostsPage";
import ProjectPage from "./pages/ProjectPage";
import PlacesPage from "./pages/PlacesPage";
import ProjectsPage from "./pages/ProjectsPage";
import NewsPage from "./pages/NewsPage";
import SettingsPage from "./pages/SettingsPage";
import GpuWidget from "./components/GpuWidget";
import StylesPage from "./pages/StylesPage";

export default function App() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const mock = settings.data?.mock;

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">AnimStudio</span>
        <nav>
          <NavLink to="/" end>Projets</NavLink>
          <NavLink to="/actualite">Actualité</NavLink>
          <NavLink to="/personnages">Personnages</NavLink>
          <NavLink to="/lieux">Lieux</NavLink>
          <NavLink to="/styles">Styles</NavLink>
          <NavLink to="/couts">Coûts</NavLink>
          <NavLink to="/parametres">Paramètres</NavLink>
        </nav>
        <GpuWidget />
        {mock !== undefined && (
          <span className={`badge ${mock ? "badge-ok" : "badge-warn"}`}
                title={mock ? "Aucun appel payant" : "Les générations sont facturées"}>
            {mock ? "Mode simulation" : "Appels réels (payants)"}
          </span>
        )}
      </header>
      <main>
        <Routes>
          <Route path="/" element={<ProjectsPage />} />
          <Route path="/projets/:id" element={<ProjectPage />} />
          <Route path="/actualite" element={<NewsPage />} />
          <Route path="/personnages" element={<CharactersPage />} />
          <Route path="/lieux" element={<PlacesPage />} />
          <Route path="/styles" element={<StylesPage />} />
          <Route path="/couts" element={<CostsPage />} />
          <Route path="/parametres" element={<SettingsPage />} />
          <Route path="*" element={<p>Page introuvable.</p>} />
        </Routes>
      </main>
    </div>
  );
}
