import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.io.*;
import java.net.URI;
import java.util.*;
import java.util.stream.*;
import javax.tools.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** JDK source trees only. Never runs annotation processors or project plugins. */
class Index extends TreeScanner<Void,Void> {
    SourcePositions pos;
    CompilationUnitTree unit;
    List<String> rows=new ArrayList<>();
    Deque<String> owners=new ArrayDeque<>();
    String range(Tree t) {
        return t==null?"null":"["+pos.getStartPosition(unit,t)+","+pos.getEndPosition(unit,t)+"]";
    }
    String q(String s) {
        return "\""+s.replace("\\","\\\\").replace("\"","\\\"").replace("\n","\\n")
              .replace("\r","\\r").replace("\t","\\t").replaceAll("[\\x00-\\x1f]"," ")+"\"";
    }
    void add(Tree t,String k,String...args) {
        String s="{\"k\":"+q(k)+",\"r\":"+range(t);
        for(int i=0;i<args.length;i+=2) s+=","+q(args[i])+":"+args[i+1];
        rows.add(s+"}");
    }
    String ranges(Stream<? extends Tree> trees) {
        return trees.map(this::range).collect(Collectors.joining(",","[","]"));
    }
    void fn(Tree t,String name,Tree body,List<? extends VariableTree> ps,boolean direct) {
        if(body==null) return;
        String p=ps.stream().map(v->"["+q(v.getName().toString())+","+q(""+v.getType())+"]")
            .collect(Collectors.joining(",","[","]"));
        add(t,"fn","name",q(name),"body",range(body),"p",p,"block",""+(body instanceof BlockTree),
            "owner",q(String.join("$",owners)),"direct",""+direct);
    }
    @Override public Void visitClass(ClassTree t,Void v) {
        owners.addLast(t.getSimpleName().toString());
        super.visitClass(t,v);
        owners.removeLast();
        return null;
    }
    void branch(Tree t,String k,Tree cond,Tree yes,Tree no) {
        while(cond instanceof ParenthesizedTree p) cond=p.getExpression();
        add(t,k,"test",range(cond),"yes",range(yes),"no",range(no));
    }
    void cases(Tree t,Tree x,List<? extends CaseTree> c) {
        add(t,"switch","test",range(x),"arms",ranges(c.stream()),"fallback",""+c.stream().anyMatch(a->a.getExpressions().isEmpty()));
    }
    @Override public Void scan(Tree t,Void v) {
        if(t==null) return null;
        if(t instanceof MethodTree m) fn(t,m.getName().toString(),m.getBody(),m.getParameters(),m.getReturnType()!=null);
        if(t instanceof LambdaExpressionTree l) fn(t,"lambda",l.getBody(),l.getParameters(),false);
        if(t instanceof IfTree i) branch(t,"if",i.getCondition(),i.getThenStatement(),i.getElseStatement());
        if(t instanceof ConditionalExpressionTree c) branch(t,"if",c.getCondition(),c.getTrueExpression(),c.getFalseExpression());
        if(t instanceof WhileLoopTree w) branch(t,"loop",w.getCondition(),w.getStatement(),null);
        if(t instanceof DoWhileLoopTree d) branch(t,"do",d.getCondition(),d.getStatement(),null);
        if(t instanceof ForLoopTree f) branch(t,"loop",f.getCondition(),f.getStatement(),null);
        if(t instanceof EnhancedForLoopTree f) branch(t,"each",f.getExpression(),f.getStatement(),null);
        if(t instanceof BinaryTree b && (b.getKind()==Tree.Kind.CONDITIONAL_AND || b.getKind()==Tree.Kind.CONDITIONAL_OR))
            branch(t,b.getKind()==Tree.Kind.CONDITIONAL_AND?"and":"or",b.getLeftOperand(),b.getRightOperand(),null);
        if(t instanceof TryTree x) add(t,"try","yes",range(x.getBlock()),"arms",ranges(x.getCatches().stream().map(c->c.getBlock())),
                "fin",range(x.getFinallyBlock()));
        if(t instanceof SwitchTree s) cases(t,s.getExpression(),s.getCases());
        if(t instanceof SwitchExpressionTree s) cases(t,s.getExpression(),s.getCases());
        if(t instanceof MethodInvocationTree m) add(t,"call","name",q(m.getMethodSelect().toString()),"arity",""+m.getArguments().size());
        if(t instanceof ReturnTree r) add(t,"return","value",range(r.getExpression()));
        if(t instanceof ThrowTree) add(t,"throw");
        if(t instanceof BreakTree) add(t,"break");
        if(t instanceof ContinueTree) add(t,"continue");
        if(t instanceof AssertTree || t instanceof YieldTree) add(t,"opaque");
        return super.scan(t,v);
    }
    public static void main(String[] args) throws IOException {
        var c=ToolProvider.getSystemJavaCompiler();
        var input=new BufferedReader(new InputStreamReader(System.in,UTF_8));
        for(String line;(line=input.readLine())!=null;) {
            String source=new String(Base64.getDecoder().decode(line),UTF_8);
            var obj=new SimpleJavaFileObject(URI.create("string:///Input.java"),JavaFileObject.Kind.SOURCE){
                public CharSequence getCharContent(boolean ignore){return source;}
            };
            var ds=new DiagnosticCollector<JavaFileObject>();
            try(var fm=c.getStandardFileManager(ds,null,UTF_8)) {
                var task=(JavacTask)c.getTask(null,fm,ds,List.of("-proc:none"),null,List.of(obj));
                var i=new Index();
                i.unit=task.parse().iterator().next();
                i.pos=Trees.instance(task).getSourcePositions();
                i.scan(i.unit,null);
                String errors=ds.getDiagnostics().stream().filter(d->d.getKind()==Diagnostic.Kind.ERROR)
                    .map(d->i.q(d.getCode())).limit(4).collect(Collectors.joining(","));
                System.out.println("{\"nodes\":["+String.join(",",i.rows)+"],\"errors\":["+errors+"]}");
            }
        }
    }
}
