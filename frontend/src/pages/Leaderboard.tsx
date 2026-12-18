import { api, API_URL } from "../api";
import { useEffect, useState } from "react";

interface LeaderboardEntry {
  rank: number;
  username: string;
  score: number;
  solved: number;
}

export default function Leaderboard() {
  const [leaderboard, setLeaderboard] = useState<LeaderboardEntry[]>([]);
  const [ratings,setRatings]=useState<{username:string;rating:number}[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api("/ratings").then(setRatings).catch(console.error);
    fetch(`${API_URL}/leaderboard/`)
      .then((res) => res.json())
      .then((data) => {
        setLeaderboard(data);
        setLoading(false);
      })
      .catch((err) => {
        console.error(err);
        setLoading(false);
      });
  }, []);

  return (
    <div className="page-wrap themed ranking">
      <h1 className="text-3xl font-bold mb-2">Leaderboard</h1>
      <p className="text-gray-400 mb-8">Each unique problem you solve earns 100 points.</p>
      
      <details className="border border-slate-700 p-4 mb-6 bg-slate-900 rounded-lg">
        <summary className="cursor-pointer">Contest ratings</summary>
        <p className="text-sm text-slate-400 my-3">Players start at 1200. Rated contests with at least two players update ratings once their results are final based on relative finish and opponent strength. Practice events never change ratings.</p>
        {!ratings.length && <p>No rated contests yet.</p>}
        {ratings.map(r=><div key={r.username} className="flex justify-between border-t border-slate-700 py-2">
          <span>{r.username}</span><strong className="text-cyan-300">{r.rating}</strong></div>)}
      </details>
      {loading ? (
        <div className="text-gray-400">Loading rankings...</div>
      ) : (
        <div className="bg-gray-800 rounded-lg shadow-lg border border-gray-700 overflow-hidden">
          <table className="w-full text-left">
            <thead className="bg-gray-700 border-b border-gray-600">
              <tr>
                <th className="px-6 py-4 font-semibold text-gray-300 w-24">Rank</th>
                <th className="px-6 py-4 font-semibold text-gray-300">Player</th>
                <th className="px-6 py-4 font-semibold text-gray-300 text-right">Solved</th>
                <th className="px-6 py-4 font-semibold text-gray-300 text-right">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-700">
              {leaderboard.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-6 py-8 text-center text-gray-400">
                    Solve a problem to take the first spot on the leaderboard.
                  </td>
                </tr>
              ) : (
                leaderboard.map((entry) => (
                  <tr key={entry.username} className="hover:bg-gray-750 transition-colors">
                    <td className="px-6 py-4">
                      <span className={`font-bold ${entry.rank === 1 ? 'text-yellow-400' : entry.rank === 2 ? 'text-gray-300' : entry.rank === 3 ? 'text-orange-400' : 'text-gray-400'}`}>
                        #{entry.rank}
                      </span>
                    </td>
                    <td className="px-6 py-4 font-medium text-blue-400">
                      {entry.username}
                    </td>
                    <td className="px-6 py-4 text-right text-gray-300">
                      {entry.solved}
                    </td>
                    <td className="px-6 py-4 text-right font-bold text-green-400">
                      {entry.score}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
