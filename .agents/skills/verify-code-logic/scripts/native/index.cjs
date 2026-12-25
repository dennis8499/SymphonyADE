// Use only our pinned compiler, never tsconfig plugins from the subject.
const ts = require(process.argv[2]);
const K=ts.SyntaxKind;
const files=JSON.parse(require("node:fs").readFileSync(0, "utf8"));
for (const [path,code] of files) {
  if(process.argv[3]==="emit"){
    const result=ts.transpileModule(code,{fileName:path,compilerOptions:{
      target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.React,
      esModuleInterop:true,experimentalDecorators:true,allowJs:true}});
    console.log(JSON.stringify(result.outputText));
    continue;
  }
  const src=ts.createSourceFile(path,code,ts.ScriptTarget.Latest,true);
  const nodes=[];
  function range(n){return n ? [n.getStart(src),n.end] : null;}
  function name(n){return n?.getText(src) || "";}
  function visit(n){
    const add=(k,data={})=>nodes.push({k,r:range(n),...data});
    const branch=(k,test,yes,no)=>add(k,{test:range(test),yes:range(yes),no:range(no)});
    if(ts.isFunctionLike(n)&&n.body){
      const cls=ts.isClassLike(n.parent)?n.parent:null;
      const decl=ts.isVariableDeclaration(n.parent)?n.parent:n;
      const top=cls?.parent===src||n.parent===src||decl.parent?.parent?.parent===src;
      const id=name(decl.name)||name(n.parent?.name)||(ts.isConstructorDeclaration(n)?"constructor":"lambda");
      add("fn",{name:id,owner:name(cls?.name),body:range(n.body),block:ts.isBlock(n.body),
        direct:top && !!decl.name && !ts.isConstructorDeclaration(n),
        instance:!!cls&&!n.modifiers?.some(m=>m.kind===K.StaticKeyword),
        p:n.parameters.map(p=>[name(p.name),name(p.type)])});
    }else if(ts.isIfStatement(n))branch("if",n.expression,n.thenStatement,n.elseStatement);
    else if(ts.isConditionalExpression(n))branch("if",n.condition,n.whenTrue,n.whenFalse);
    else if(ts.isForStatement(n))branch("loop",n.condition,n.statement);
    else if(ts.isWhileStatement(n)||ts.isDoStatement(n))branch(ts.isDoStatement(n)?"do":"loop",n.expression,n.statement);
    else if(ts.isForOfStatement(n)||ts.isForInStatement(n))branch("each",n.expression,n.statement);
    else if(ts.isBinaryExpression(n)){
      const op=({"&&":"and","||":"or","??":"coalesce"})[name(n.operatorToken)];
      if(op)branch(op,n.left,n.right);
    }else if(ts.isSwitchStatement(n))add("switch",{test:range(n.expression),
        arms:n.caseBlock.clauses.map(range),fallback:n.caseBlock.clauses.some(ts.isDefaultClause)});
    else if(ts.isTryStatement(n))add("try",{yes:range(n.tryBlock),arms:n.catchClause?[range(n.catchClause.block)]:[],fin:range(n.finallyBlock)});
    else if(ts.isCallExpression(n))add("call",{name:name(n.expression),arity:n.arguments.length});
    else if(ts.isReturnStatement(n))add("return",{value:range(n.expression)});
    else if(ts.isThrowStatement(n))add("throw");
    else if(ts.isBreakStatement(n))add("break");
    else if(ts.isContinueStatement(n))add("continue");
    if(n.questionDotToken||ts.isYieldExpression(n))add("opaque");
    ts.forEachChild(n,visit);
  }
  visit(src);
  console.log(JSON.stringify({nodes,errors:src.parseDiagnostics.map(d=>String(d.code)).slice(0,4)}));
}
