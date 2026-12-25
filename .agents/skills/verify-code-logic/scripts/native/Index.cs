// Parse supplied text only. No project evaluation, generators or source assemblies.
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

class Indexer
{
    static int[]? R(SyntaxNode? x) => x == null ? null : [x.SpanStart, x.Span.End];
    static object? Visit(SyntaxNode n)
    {
        object Branch(string k, SyntaxNode? test, SyntaxNode yes, SyntaxNode? no = null)
            => new { k, r = R(n), test = R(test), yes = R(yes), no = R(no) };
        object Fn(string name, SyntaxNode body, IEnumerable<ParameterSyntax> ps, bool direct = true)
        {
            var owner = string.Join(".", n.Ancestors().Reverse().Select(a => a switch {
                BaseNamespaceDeclarationSyntax ns => ns.Name.ToString(),
                BaseTypeDeclarationSyntax c => c.Identifier.ValueText,
                _ => null
            }).Where(x => x != null));
            return new { k = "fn", r = R(n), name, owner, body = R(body), block = body is BlockSyntax,
                direct, p = ps.Select(p => new[] {p.Identifier.ValueText, p.Type?.ToString() ?? ""}) };
        }
        switch(n)
        {
            case BaseMethodDeclarationSyntax m:
                var b = (SyntaxNode?)m.Body ?? m.ExpressionBody?.Expression;
                if (b == null) return null;
                return Fn(m is MethodDeclarationSyntax method ? method.Identifier.ValueText : m.Kind().ToString(),
                          b, m.ParameterList.Parameters, m is MethodDeclarationSyntax);
            case AccessorDeclarationSyntax a when a.Body != null || a.ExpressionBody != null:
                return Fn(a.Keyword.ValueText, (SyntaxNode?)a.Body ?? a.ExpressionBody!.Expression, [], false);
            case PropertyDeclarationSyntax p when p.ExpressionBody != null:
                return Fn(p.Identifier.ValueText, p.ExpressionBody.Expression, [], false);
            case LocalFunctionStatementSyntax l when l.Body != null || l.ExpressionBody != null:
                return Fn(l.Identifier.ValueText,(SyntaxNode?)l.Body ?? l.ExpressionBody!.Expression,l.ParameterList.Parameters,false);
            case AnonymousFunctionExpressionSyntax a:
                return Fn("lambda", (SyntaxNode?)a.Block ?? a.ExpressionBody!, a switch {
                    SimpleLambdaExpressionSyntax l => [l.Parameter],
                    ParenthesizedLambdaExpressionSyntax l => l.ParameterList.Parameters,
                    _ => Array.Empty<ParameterSyntax>() },false);
            case IfStatementSyntax i: return Branch("if",i.Condition,i.Statement,i.Else?.Statement);
            case ConditionalExpressionSyntax c: return Branch("if",c.Condition,c.WhenTrue,c.WhenFalse);
            case WhileStatementSyntax w: return Branch("loop",w.Condition,w.Statement);
            case DoStatementSyntax d: return Branch("do",d.Condition,d.Statement);
            case ForStatementSyntax f: return Branch("loop",f.Condition,f.Statement);
            case CommonForEachStatementSyntax f: return Branch("each",f.Expression,f.Statement);
            case BinaryExpressionSyntax e when e.IsKind(SyntaxKind.LogicalAndExpression) || e.IsKind(SyntaxKind.LogicalOrExpression):
                return Branch(e.IsKind(SyntaxKind.LogicalAndExpression)?"and":"or",e.Left,e.Right);
            case BinaryExpressionSyntax e when e.IsKind(SyntaxKind.CoalesceExpression):
                return Branch("coalesce",e.Left,e.Right);
            case SwitchStatementSyntax s: return new {k="switch",r=R(n),test=R(s.Expression),
                arms=s.Sections.Select(x=> R(x)), fallback=s.Sections.Any(x=>x.Labels.Any(l=>l is DefaultSwitchLabelSyntax))};
            case SwitchExpressionSyntax s: return new {k="switch",r=R(n),test=R(s.GoverningExpression),
                arms=s.Arms.Select(x=> R(x.Expression)), fallback=s.Arms.Any(x=>x.Pattern is DiscardPatternSyntax)};
            case TryStatementSyntax t: return new {k="try",r=R(n),yes=R(t.Block),arms=t.Catches.Select(c=>R(c.Block)),fin=R(t.Finally?.Block)};
            case InvocationExpressionSyntax i: return new {k="call",r=R(n),name=i.Expression.ToString(),arity=i.ArgumentList.Arguments.Count};
            case ReturnStatementSyntax x: return new {k="return",r=R(n),value=R(x.Expression)};
            case ThrowStatementSyntax or ThrowExpressionSyntax: return new {k="throw",r=R(n)};
            case BreakStatementSyntax: return new {k="break",r=R(n)};
            case ContinueStatementSyntax: return new {k="continue",r=R(n)};
            case GotoStatementSyntax or YieldStatementSyntax or ConditionalAccessExpressionSyntax: return new {k="opaque",r=R(n)};
        }
        return null;
    }
    public static void Main()
    {
        foreach (string source in JsonSerializer.Deserialize<string[]>(Console.In.ReadToEnd())!)
        {
            var tree=CSharpSyntaxTree.ParseText(source);
            var root=tree.GetRoot();
            var nodes=root.DescendantNodes().Select(Visit).Where(v=>v!=null).ToList();
            if (root is CompilationUnitSyntax unit && unit.Members.OfType<GlobalStatementSyntax>().Any()) {
                var stmts=unit.Members.OfType<GlobalStatementSyntax>();
                int[] span=[stmts.First().SpanStart,stmts.Last().Span.End];
                nodes.Add(new { k="fn",name="<main>", owner="", r=span, body=span,block=false,direct=false,p=Array.Empty<object>() });
            }
            var errors=tree.GetDiagnostics().Where(d=>d.Severity==DiagnosticSeverity.Error).Select(d=>d.Id).Take(4).ToList();
            if(root.DescendantTrivia().Any(t=>t.IsKind(SyntaxKind.DisabledTextTrivia))) errors.Add("conditional compilation");
            Console.WriteLine(JsonSerializer.Serialize(new {nodes, errors}));
        }
    }
}
