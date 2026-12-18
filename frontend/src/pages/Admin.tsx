import { languages, generateBoilerplate, type Signature } from "../utils/boilerplateGenerator";
import { API_URL } from "../api";
import { useState, useEffect } from 'react';
import { configureTypeScript } from "../utils/nodeTypes";
import Editor from '@monaco-editor/react';
import { useAuth } from '../contexts/AuthContext';

interface Problem {
  id: string;
  title: string;
  difficulty: string;
  signature_schema?: Signature;
  published?: boolean;
}

import Performance from "./Performance";
import Rejudge from "./Rejudge";
import Editorials from "./Editorials";

export default function Admin() {
  const [problems, setProblems] = useState<Problem[]>([]);
  const [selectedProblem, setSelectedProblem] = useState<string>("");
  const [language, setLanguage] = useState("python");
  const [references, setReferences] = useState<Record<string,string>>({});
  const referenceKey = selectedProblem + "/" + language;
  const referenceCode = references[referenceKey] ?? generateBoilerplate(
    problems.find(p => p.id === selectedProblem)?.signature_schema, language);
  const setReferenceCode = (code:string) => setReferences(prev=>({...prev,[referenceKey]:code}));
  const [inputs, setInputs] = useState("");
  const [isGenerating, setIsGenerating] = useState(false);
  const [result, setResult] = useState<any>(null);
  
  // Custom checker states
  const [hasCustomChecker, setHasCustomChecker] = useState(false);
  const [checkerCode, setCheckerCode] = useState("def check(input_data: str, user_output: str) -> bool:\n    # Write your logic here\n    # Return True if the user's output is correct\n    return False\n");
  const [isSavingChecker, setIsSavingChecker] = useState(false);
  
  const [activeTab, setActiveTab] = useState<'create' | 'testcases' | 'performance' | 'rejudge' | 'editorials'>('create');
  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newDifficulty, setNewDifficulty] = useState("EASY");
  const [newTopics, setNewTopics] = useState("");
  const [newTimeLimit, setNewTimeLimit] = useState(1.0);
  const [newMemoryLimit, setNewMemoryLimit] = useState(256);
  const [isCreating, setIsCreating] = useState(false);
  const [newDraft, setNewDraft] = useState(false);
  const [signatureSchema, setSignatureSchema] = useState({
    function_name: "solve",
    return_type: "integer",
    parameters: [] as { name: string; type: string }[]
  });
  
  const { token } = useAuth();

  const fetchProblems = async () => {
    try {
      const res = await fetch(`${API_URL}/admin/problems/`, { headers: { 'Authorization': `Bearer ${token}` } });
      const data = await res.json();
      setProblems(data);
      if(data.length > 0 && !selectedProblem) {
        handleProblemChange(data[0].id, data);
      }
    } catch(err) {
      console.error(err);
    }
  };

  useEffect(() => {
    fetchProblems();
  }, [token]);

  const handleCreateProblem = async () => {
    setIsCreating(true);
    try {
        const response = await fetch(`${API_URL}/admin/problems/`, {
            method: 'POST',
            headers: { 
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({
                title: newTitle,
                description: newDescription,
                difficulty: newDifficulty,
                topics: newTopics,
                time_limit: newTimeLimit,
                memory_limit: newMemoryLimit,
                signature_schema: {...signatureSchema,io_version:2},
                published: !newDraft
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error((Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail) || "Failed to create problem");
        alert("Problem created successfully! Now you can generate its testcases.");
        
        // Refresh problems
        const pRes = await fetch(`${API_URL}/admin/problems/`, { headers: { 'Authorization': `Bearer ${token}` } });
        const pData = await pRes.json();
        setProblems(pData);
        
        // Reset form & go to testcases
        setNewTitle(""); setNewDescription(""); setNewTopics(""); setNewDraft(false);
        setSignatureSchema({ function_name: "solve", return_type: "integer", parameters: [] });
        setActiveTab('testcases');
        handleProblemChange(data.id, pData);
    } catch(err: any) {
        alert(err.message);
    } finally {
        setIsCreating(false);
    }
  };

  const togglePublished = async () => {
    const current = problems.find(p => p.id === selectedProblem);
    if (!current) return;
    const published = current.published === false;
    const response = await fetch(`${API_URL}/admin/problems/${selectedProblem}/visibility`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
      body: JSON.stringify({ published })
    });
    if (!response.ok) { alert("Could not change visibility."); return; }
    setProblems(prev => prev.map(p => p.id === selectedProblem ? { ...p, published } : p));
  };

  const handleProblemChange = (id: string, problemList = problems) => {
    setSelectedProblem(id);
    setSamples(0);
    const p = problemList.find((x: any) => x.id === id);
    if (p) {
      setHasCustomChecker((p as any).has_custom_checker || false);
      if ((p as any).checker_code) {
        setCheckerCode((p as any).checker_code);
      } else {
        setCheckerCode("def check(input_data: str, user_output: str) -> bool:\n    # Write your logic here\n    # Return True if the user's output is correct\n    return False\n");
      }
    }
  };

  const jsonInput=problems.find(p=>p.id===selectedProblem)?.signature_schema?.io_version===2;
  const [samples,setSamples]=useState(0);
  const handleGenerate = async () => {
    if (!selectedProblem) return;
    setIsGenerating(true);
    setResult(null);
    const sanitizedInputs = inputs.replace(/\r/g, '');
    const inputList = (jsonInput?sanitizedInputs.split('\n'):sanitizedInputs.split('\n\n')).filter(i => i.trim() !== '');

    try {
      const response = await fetch(`${API_URL}/admin/problems/${selectedProblem}/generate-testcases`, {
        method: 'POST',
        headers: { 
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({
          reference_code: referenceCode,
          language,
          sample_count: samples,
          inputs: inputList
        })
      });
      
      const data = await response.json();
      if (!response.ok) {
        setResult({ type: 'error', message: (Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail) || 'Failed to generate test cases.' });
      } else {
        setResult({ type: 'success', message: data.message, cases: data.cases });
      }
    } catch (err: any) {
      setResult({ type: 'error', message: err.message });
    } finally {
      setIsGenerating(false);
    }
  };

  const handleSaveChecker = async () => {
    if (!selectedProblem) return;
    setIsSavingChecker(true);
    try {
      const response = await fetch(`${API_URL}/admin/problems/${selectedProblem}/checker`, {
        method: 'PUT',
        headers: { 
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`
        },
        body: JSON.stringify({
          has_custom_checker: hasCustomChecker,
          checker_code: checkerCode
        })
      });
      const data = await response.json();
      if (!response.ok) throw new Error((Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail) || 'Failed to save checker');
      alert('Custom checker settings saved successfully!');
    } catch (err: any) {
      alert(`Error saving checker: ${err.message}`);
    } finally {
      setIsSavingChecker(false);
    }
  };

  return (
    <div className="admin-panel flex flex-col h-[calc(100vh-64px)] overflow-hidden bg-[#1e1e1e] text-gray-200">
      <div className="bg-gray-800 border-b border-gray-700 flex px-6 py-3 space-x-4 whitespace-nowrap overflow-x-auto shrink-0">
        <button 
          onClick={() => setActiveTab('create')} aria-pressed={activeTab === 'create'}
          className={`px-4 py-2 rounded font-bold transition-colors ${activeTab === 'create' ? 'bg-purple-600 text-white' : 'text-gray-400 hover:text-white'}`}
        >
          Create New Problem
        </button>
        <button 
          onClick={() => setActiveTab('testcases')} aria-pressed={activeTab === 'testcases'}
          className={`px-4 py-2 rounded font-bold transition-colors ${activeTab === 'testcases' ? 'bg-purple-600 text-white' : 'text-gray-400 hover:text-white'}`}
        >
          Test Case & Checker Engine
        </button>
        <button onClick={() => setActiveTab("performance")} aria-pressed={activeTab==="performance"}
          className={"px-4 py-2 rounded font-bold " + (activeTab==="performance" ? "bg-purple-600" : "text-gray-400 hover:text-white")}>
          Performance
        </button>
        <button onClick={() => setActiveTab("rejudge")} aria-pressed={activeTab==="rejudge"}
          className={"px-4 py-2 rounded font-bold " + (activeTab==="rejudge" ? "bg-purple-600" : "text-gray-400 hover:text-white")}>
          Rejudge
        </button>
        <button onClick={() => setActiveTab("editorials")} aria-pressed={activeTab==="editorials"}
          className={"px-4 py-2 rounded font-bold " + (activeTab==="editorials" ? "bg-purple-600" : "text-gray-400 hover:text-white")}>
          Editorials
        </button>
      </div>

      <div className="admin-columns flex flex-1 overflow-hidden">
        {activeTab === 'editorials' ? <Editorials/> : activeTab === 'rejudge' ? <Rejudge/> : activeTab === 'performance' ? <Performance/> : activeTab === 'create' ? (
          <div className="w-full max-w-3xl mx-auto p-8 overflow-y-auto">
            <h2 className="text-2xl font-bold mb-6 text-purple-400">Create New Problem</h2>
            <div className="space-y-4">
              <div>
                <label htmlFor="new-title" className="block text-sm font-semibold mb-1">Title</label>
                <input id="new-title" value={newTitle} onChange={e => setNewTitle(e.target.value)} className="w-full bg-gray-800 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500" placeholder="e.g. Reverse Linked List" />
              </div>
              <div className="flex space-x-4">
                <div className="w-1/3">
                  <label htmlFor="new-difficulty" className="block text-sm font-semibold mb-1">Difficulty</label>
                  <select id="new-difficulty" value={newDifficulty} onChange={e => setNewDifficulty(e.target.value)} className="w-full bg-gray-800 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500">
                    <option value="EASY">EASY</option>
                    <option value="MEDIUM">MEDIUM</option>
                    <option value="HARD">HARD</option>
                  </select>
                </div>
                <div className="w-1/3">
                  <label htmlFor="new-time" className="block text-sm font-semibold mb-1">Time Limit (s)</label>
                  <input id="new-time" type="number" step="0.1" value={newTimeLimit} onChange={e => setNewTimeLimit(parseFloat(e.target.value))} className="w-full bg-gray-800 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500" />
                </div>
                <div className="w-1/3">
                  <label htmlFor="new-memory" className="block text-sm font-semibold mb-1">Memory Limit (MB)</label>
                  <input id="new-memory" type="number" value={newMemoryLimit} onChange={e => setNewMemoryLimit(parseInt(e.target.value))} className="w-full bg-gray-800 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500" />
                </div>
              </div>
              <div>
                <label htmlFor="new-topics" className="block text-sm font-semibold mb-1">Topics (comma separated)</label>
                <input id="new-topics" value={newTopics} onChange={e => setNewTopics(e.target.value)} className="w-full bg-gray-800 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500" placeholder="e.g. Array, Two Pointers, Math" />
              </div>
              <div>
                <label className="block text-sm font-semibold mb-1">Metadata Schema (Function Signature)</label>
                <div className="bg-gray-800 border border-gray-700 rounded p-4 space-y-4">
                  <div className="flex space-x-4">
                    <div className="w-1/2">
                      <label htmlFor="new-function" className="block text-xs font-semibold mb-1 text-gray-400">Function Name</label>
                      <input id="new-function"
                        value={signatureSchema.function_name} 
                        onChange={e => setSignatureSchema({...signatureSchema, function_name: e.target.value})}
                        className="w-full bg-gray-900 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500 text-sm" 
                      />
                    </div>
                    <div className="w-1/2">
                      <label htmlFor="new-return" className="block text-xs font-semibold mb-1 text-gray-400">Return Type</label>
                      <select id="new-return"
                        value={signatureSchema.return_type} 
                        onChange={e => setSignatureSchema({...signatureSchema, return_type: e.target.value})}
                        className="w-full bg-gray-900 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500 text-sm"
                      >
                        <option value="integer">integer</option>
                        <option value="string">string</option>
                        <option value="boolean">boolean</option>
                        <option value="list<integer>">list&lt;integer&gt;</option>
                        <option value="list<string>">list&lt;string&gt;</option>
                      </select>
                    </div>
                  </div>
                  
                  <div>
                    <label className="block text-xs font-semibold mb-2 text-gray-400">Parameters</label>
                    {signatureSchema.parameters.map((param, idx) => (
                      <div key={idx} className="flex space-x-4 mb-2 items-center">
                        <input 
                          value={param.name}
                          onChange={e => {
                            const newParams = [...signatureSchema.parameters];
                            newParams[idx].name = e.target.value;
                            setSignatureSchema({...signatureSchema, parameters: newParams});
                          }}
                          placeholder="Name (e.g. nums)"
                          aria-label={`Parameter ${idx + 1} name`}
                          className="w-5/12 bg-gray-900 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500 text-sm"
                        />
                        <select aria-label={`Parameter ${idx + 1} type`}
                          value={param.type}
                          onChange={e => {
                            const newParams = [...signatureSchema.parameters];
                            newParams[idx].type = e.target.value;
                            setSignatureSchema({...signatureSchema, parameters: newParams});
                          }}
                          className="w-5/12 bg-gray-900 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500 text-sm"
                        >
                          <option value="integer">integer</option>
                          <option value="string">string</option>
                          <option value="boolean">boolean</option>
                          <option value="list<integer>">list&lt;integer&gt;</option>
                          <option value="list<string>">list&lt;string&gt;</option>
                        </select>
                        <button 
                          onClick={() => {
                            const newParams = signatureSchema.parameters.filter((_, i) => i !== idx);
                            setSignatureSchema({...signatureSchema, parameters: newParams});
                          }}
                          className="w-2/12 bg-red-600 hover:bg-red-700 text-white rounded p-2 text-sm font-bold"
                        >
                          Remove
                        </button>
                      </div>
                    ))}
                    <button 
                      onClick={() => {
                        setSignatureSchema({
                          ...signatureSchema, 
                          parameters: [...signatureSchema.parameters, { name: "", type: "integer" }]
                        });
                      }}
                      className="bg-gray-700 hover:bg-gray-600 text-white rounded px-3 py-1 text-sm font-bold mt-2"
                    >
                      + Add Parameter
                    </button>
                  </div>
                </div>
              </div>
              <div>
                <label htmlFor="new-description" className="block text-sm font-semibold mb-1">Description (Markdown Supported)</label>
                <textarea id="new-description" value={newDescription} onChange={e => setNewDescription(e.target.value)} className="w-full h-64 bg-gray-800 border border-gray-700 rounded p-3 font-mono text-sm focus:outline-none focus:border-purple-500" placeholder="Write problem description here..."></textarea>
              </div>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={newDraft} onChange={e => setNewDraft(e.target.checked)} />
                Keep as draft: hidden from players until published (use this for rated-contest problems)
              </label>
              <button 
                onClick={handleCreateProblem}
                disabled={isCreating || !newTitle.trim() || !newDescription.trim()}
                className="w-full bg-purple-600 hover:bg-purple-700 text-white font-bold py-3 rounded disabled:opacity-50 transition-colors"
              >
                {isCreating ? 'Creating...' : 'Create Problem'}
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="w-1/2 p-6 overflow-y-auto border-r border-gray-800">
              <h2 className="text-2xl font-bold mb-6 text-purple-400">Reference Solution Engine</h2>
              <p className="text-gray-400 mb-6 text-sm">
                Write a perfect reference solution. The system will automatically calculate the expected outputs for your test cases and save them as hidden tests unless you explicitly select public examples.
              </p>

              <div className="mb-4">
                <label htmlFor="target-problem" className="block text-sm font-semibold mb-2">Target Problem</label>
                <select id="target-problem"
                  className="w-full bg-gray-800 border border-gray-700 rounded p-2 focus:outline-none focus:border-purple-500"
                  value={selectedProblem}
                  onChange={e => handleProblemChange(e.target.value)}
                >
                  {problems.map(p => (
                    <option key={p.id} value={p.id}>{p.title} ({p.difficulty}){p.published === false ? " · draft" : ""}</option>
                  ))}
                </select>
                {selectedProblem && <button className="mt-2 text-sm text-purple-300" onClick={togglePublished}>
                  {problems.find(p => p.id === selectedProblem)?.published === false ? "Publish to players" : "Return to draft"}
                </button>}
              </div>

              <div className="mb-4">
                <label htmlFor="test-inputs" className="block text-sm font-semibold mb-2">{jsonInput?"One JSON argument array per line":"Separate cases by a blank line"}</label>
                <textarea id="test-inputs"
                  className="w-full h-48 bg-gray-800 border border-gray-700 rounded p-3 font-mono text-sm focus:outline-none focus:border-purple-500"
                  placeholder={jsonInput?"[[2,7,11,15],9]\n[[3,2,4],6]":"[2,7,11,15]\n9\n\n[3,2,4]\n6"}
                  value={inputs}
                  onChange={e => setInputs(e.target.value)}
                ></textarea>
                <label className="block mt-3 text-sm">Public examples at the start of this batch
                  <input className="ml-2 w-20 bg-gray-800" type="number" min={0} max={200} value={samples}
                    onChange={e=>setSamples(Math.max(0,Number(e.target.value)))}/>
                </label>
              </div>
              
              <button 
                onClick={handleGenerate}
                disabled={isGenerating || !selectedProblem || !referenceCode.trim() || !inputs.trim()}
                className="w-full bg-purple-600 hover:bg-purple-700 text-white font-bold py-3 rounded disabled:opacity-50 transition-colors"
              >
                {isGenerating ? 'Evaluating & Saving...' : 
                 !selectedProblem ? 'Error: No Problem Selected (Refresh Page)' :
                 !inputs.trim() ? 'Enter Inputs to Generate' :
                 !referenceCode.trim() ? 'Enter Reference Code to Generate' :
                 'Generate test cases'}
              </button>

              {result && (
                <div className={`mt-6 p-4 rounded border ${result.type === 'error' ? 'bg-red-900/30 border-red-800 text-red-300' : 'bg-green-900/30 border-green-800 text-green-300'}`}>
                  <p className="font-bold">{result.type === 'error' ? 'Error' : 'Success'}</p>
                  <p className="text-sm mt-1">{result.message}</p>
                  
                  {result.cases && (
                    <div className="mt-4 space-y-3">
                      {result.cases.map((c: any, i: number) => (
                        <div key={i} className="bg-gray-900 p-3 rounded border border-gray-700 text-xs font-mono">
                          <div className="text-gray-400 mb-1">Input:</div>
                          <div className="mb-2 whitespace-pre-wrap">{c.input}</div>
                          <div className="text-gray-400 mb-1">Generated Output:</div>
                          <div className="text-purple-400 whitespace-pre-wrap">{c.generated_output}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
            
            <div className="w-1/2 flex flex-col">
              <div className={hasCustomChecker ? "h-1/2 flex flex-col border-b border-gray-800" : "flex-1 flex flex-col"}>
                <div className="bg-gray-800 px-4 py-2 flex items-center justify-between border-b border-gray-700">
                  <span className="font-semibold text-gray-300">Reference Solution</span>
                  <select aria-label="Reference solution language"
                    value={language}
                    onChange={e => setLanguage(e.target.value)}
                    className="bg-gray-700 text-gray-200 border-none rounded px-2 py-1 text-sm focus:outline-none"
                  >
                    {Object.entries(languages).map(([id,label]) =>
                      <option key={id} value={id}>{label}</option>)}
                  </select>
                </div>
                <div className="flex-1 relative">
                  <Editor
                    height="100%"
                    key={referenceKey}
                    beforeMount={language === "typescript" ? configureTypeScript : undefined}
                    language={language}
                    theme="vs-dark"
                    value={referenceCode}
                    onChange={(val) => setReferenceCode(val || "")}
                    options={{ minimap: { enabled: false }, fontSize: 14, padding: { top: 16 } }}
                  />
                </div>
              </div>

              <div className="bg-gray-800 px-4 py-3 flex items-center justify-between border-b border-gray-700">
                <label className="flex items-center cursor-pointer text-sm font-semibold">
                  <input 
                    type="checkbox" 
                    checked={hasCustomChecker}
                    onChange={e => setHasCustomChecker(e.target.checked)}
                    className="mr-2 rounded bg-gray-700 border-gray-600 text-purple-600 focus:ring-purple-500" 
                  />
                  Use Custom Checker (Special Judge)
                </label>
                <button 
                  onClick={handleSaveChecker}
                  disabled={isSavingChecker}
                  className="bg-purple-600 hover:bg-purple-700 text-white px-3 py-1 text-xs font-bold rounded"
                >
                  {isSavingChecker ? "Saving..." : "Save Settings"}
                </button>
              </div>

              {hasCustomChecker && (
                <div className="flex-1 flex flex-col">
                   <div className="bg-[#1e1e1e] px-4 py-2 text-xs text-gray-400 border-b border-gray-800 font-mono">
                     Language: Python | Must define: def check(input_data: str, user_output: str) -&gt; bool:
                   </div>
                   <div className="flex-1 relative">
                     <Editor
                       height="100%"
                       language="python"
                       theme="vs-dark"
                       value={checkerCode}
                       onChange={(val) => setCheckerCode(val || "")}
                       options={{ minimap: { enabled: false }, fontSize: 14, padding: { top: 16 } }}
                     />
                   </div>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
