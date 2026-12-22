import Navbar from "../components/Navbar";
import BackgroundGlow from "../components/BackgroundGlow";
import { ArchitectureContent } from "../components/HowItWorks";

export default function Architecture() {
  return (
    <div className="relative min-h-screen overflow-hidden bg-[#020617]">
      <BackgroundGlow />
      <Navbar />
      <main>
        <ArchitectureContent />
      </main>
    </div>
  );
}
