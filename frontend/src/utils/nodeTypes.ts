import type { Monaco } from '@monaco-editor/react';

// Keep the starter's Node input API available to Monaco without bundling @types/node.
export function configureTypeScript(monaco: Monaco) {
    const ts = monaco.typescript?.typescriptDefaults;
    const uri = 'file:///node-input.d.ts';
    if (!ts || ts.getExtraLibs()[uri]) return;
    ts.addExtraLib(
        "declare module 'node:fs' { export function readFileSync(fd: number, encoding: 'utf8'): string; }",
        uri
    );
    ts.setCompilerOptions({
        ...ts.getCompilerOptions(),
        target: monaco.typescript.ScriptTarget.ES2022,
        module: monaco.typescript.ModuleKind.CommonJS,
        strict: true
    });
}
