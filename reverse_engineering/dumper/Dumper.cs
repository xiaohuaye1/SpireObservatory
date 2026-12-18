using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Emit;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Text;

class TypeProvider : ISignatureTypeProvider<string, object>
{
    private readonly MetadataReader md;
    public TypeProvider(MetadataReader reader) { md = reader; }
    public string GetPrimitiveType(PrimitiveTypeCode c) { return c.ToString(); }
    public string GetTypeFromDefinition(MetadataReader r, TypeDefinitionHandle h, byte k) { return Program.TypeName(r, h); }
    public string GetTypeFromReference(MetadataReader r, TypeReferenceHandle h, byte k) { return Program.TypeName(r, h); }
    public string GetTypeFromSpecification(MetadataReader r, object c, TypeSpecificationHandle h, byte k)
    {
        return r.GetTypeSpecification(h).DecodeSignature(this, c);
    }
    public string GetSZArrayType(string e) { return e + "[]"; }
    public string GetArrayType(string e, ArrayShape s) { return e + "[,]" + (s.Rank > 1 ? "rank" + s.Rank : ""); }
    public string GetGenericInstantiation(string g, ImmutableArray<string> args) { return g + "<" + string.Join(", ", args) + ">"; }
    public string GetByReferenceType(string e) { return "ref " + e; }
    public string GetPointerType(string e) { return e + "*"; }
    public string GetPinnedType(string e) { return e; }
    public string GetModifiedType(string m, string u, bool required) { return u; }
    public string GetGenericTypeParameter(object c, int i) { return "!" + i; }
    public string GetGenericMethodParameter(object c, int i) { return "!!" + i; }
    public string GetFunctionPointerType(MethodSignature<string> sig) { return "fnptr<" + sig.ReturnType + ">(" + string.Join(",", sig.ParameterTypes) + ")"; }
}

class Program
{
    static MetadataReader md;
    static PEReader pe;
    static TypeProvider tp;
    static Dictionary<int, OpCode> opcodes;

    static void Main(string[] args)
    {
        if (args.Length < 2) { Console.WriteLine("usage: Dumper <dll> types|dump|method|const <names...>"); return; }
        using (var fs = File.OpenRead(args[0]))
        using (pe = new PEReader(fs))
        {
            md = pe.GetMetadataReader();
            tp = new TypeProvider(md);
            BuildOpcodes();
            string mode = args[1].ToLowerInvariant();
            bool il = false;
            var filters = new List<string>();
            for (int i = 2; i < args.Length; i++)
            {
                if (args[i] == "--il") il = true;
                else filters.Add(args[i]);
            }
            if (mode == "types")
            {
                foreach (var th in md.TypeDefinitions)
                {
                    string full = TypeName(md, th);
                    if (filters.Count > 0 && !filters.Any(f => full.IndexOf(f, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                    var td = md.GetTypeDefinition(th);
                    Console.WriteLine(full + "\tmethods=" + td.GetMethods().Count + "\tfields=" + td.GetFields().Count + "\tprops=" + td.GetProperties().Count);
                }
            }
            else if (mode == "dump")
            {
                foreach (var th in md.TypeDefinitions)
                {
                    string full = TypeName(md, th);
                    if (filters.Count > 0 && !filters.Any(f => full.IndexOf(f, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                    DumpType(th, il);
                }
            }
            else if (mode == "method")
            {
                string tf = filters.Count > 0 ? filters[0] : "";
                string mf = filters.Count > 1 ? filters[1] : "";
                foreach (var th in md.TypeDefinitions)
                {
                    string full = TypeName(md, th);
                    if (full.IndexOf(tf, StringComparison.OrdinalIgnoreCase) < 0) continue;
                    var td = md.GetTypeDefinition(th);
                    foreach (var mh in td.GetMethods())
                    {
                        var m = md.GetMethodDefinition(mh);
                        string name = md.GetString(m.Name);
                        if (mf.Length > 0 && name.IndexOf(mf, StringComparison.OrdinalIgnoreCase) < 0) continue;
                        DumpMethod(th, mh, true, true);
                    }
                }
            }
            else if (mode == "const")
            {
                foreach (var th in md.TypeDefinitions)
                {
                    string full = TypeName(md, th);
                    if (filters.Count > 0 && !filters.Any(f => full.IndexOf(f, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                    var td = md.GetTypeDefinition(th);
                    bool any = false;
                    foreach (var fh in td.GetFields())
                    {
                        var f = md.GetFieldDefinition(fh);
                        if (f.GetDefaultValue().IsNil) continue;
                        if (!any) { Console.WriteLine("== " + full + " =="); any = true; }
                        Console.WriteLine("  " + md.GetString(f.Name) + " = " + ConstValue(f));
                    }
                }
            }
            else if (mode == "fld")
            {
                foreach (var fh in md.FieldDefinitions)
                {
                    var f = md.GetFieldDefinition(fh);
                    string fname = md.GetString(f.Name);
                    if (filters.Count > 0 && !filters.Any(x => fname.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                    string decl = TypeName(md, f.GetDeclaringType());
                    string ft = "";
                    try { ft = f.DecodeSignature(tp, null); } catch { }
                    string rvaInfo = "";
                    try
                    {
                        int rva = f.GetRelativeVirtualAddress();
                        if (rva != 0)
                        {
                            var block = pe.GetSectionData(rva);
                            int n = Math.Min(64, block.Length);
                            var bytes = block.GetContent(0, n).ToArray();
                            rvaInfo = " RVA=0x" + rva.ToString("X") + " bytes=" + BitConverter.ToString(bytes);
                        }
                    }
                    catch { }
                    Console.WriteLine(decl + " :: " + fname + " : " + ft + rvaInfo);
                }
            }
            else if (mode == "decls")
            {
                foreach (var th in md.TypeDefinitions)
                {
                    var td = md.GetTypeDefinition(th);
                    foreach (var mh in td.GetMethods())
                    {
                        var m = md.GetMethodDefinition(mh);
                        string name = md.GetString(m.Name);
                        if (filters.Count > 0 && !filters.Any(x => name.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                        string sig = "";
                        try
                        {
                            var ms = m.DecodeSignature(tp, null);
                            sig = ms.ReturnType + " " + name + "(" + string.Join(", ", ms.ParameterTypes) + ")";
                        }
                        catch { sig = name; }
                        Console.WriteLine(TypeName(md, th) + " :: " + sig);
                    }
                }
            }
            else if (mode == "xref")
            {
                foreach (var th in md.TypeDefinitions)
                {
                    var td = md.GetTypeDefinition(th);
                    foreach (var mh in td.GetMethods())
                    {
                        var m = md.GetMethodDefinition(mh);
                        if (m.RelativeVirtualAddress == 0) continue;
                        MethodBodyBlock body;
                        try { body = pe.GetMethodBody(m.RelativeVirtualAddress); } catch { continue; }
                        var bytes = body.GetILBytes();
                        foreach (var tokStr in IlTokens(bytes))
                        {
                            if (!filters.Any(x => tokStr.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0)) continue;
                            Console.WriteLine(TypeName(md, th) + " :: " + md.GetString(m.Name) + " -> " + tokStr);
                        }
                    }
                }
            }
        }
    }

    static IEnumerable<string> IlTokens(byte[] il)
    {
        int i = 0;
        while (i < il.Length)
        {
            int key = il[i++];
            if (key == 0xfe && i < il.Length) key = 0xfe00 | il[i++];
            OpCode op;
            if (!opcodes.TryGetValue(key, out op)) yield break;
            int size = 0;
            int tok = -1;
            switch (op.OperandType)
            {
                case OperandType.InlineNone: size = 0; break;
                case OperandType.ShortInlineI:
                case OperandType.ShortInlineVar: size = 1; break;
                case OperandType.InlineVar: size = 2; break;
                case OperandType.InlineI:
                case OperandType.ShortInlineR:
                case OperandType.InlineBrTarget:
                case OperandType.InlineField:
                case OperandType.InlineMethod:
                case OperandType.InlineType:
                case OperandType.InlineTok:
                case OperandType.InlineSig:
                case OperandType.InlineString:
                case OperandType.InlineI8:
                case OperandType.InlineR:
                    size = 4; break;
                case OperandType.ShortInlineBrTarget: size = 1; break;
                case OperandType.InlineSwitch:
                    {
                        int n = BitConverter.ToInt32(il, i);
                        size = 4 + 4 * n;
                        break;
                    }
                default: yield break;
            }
            if (op.OperandType == OperandType.InlineMethod || op.OperandType == OperandType.InlineField || op.OperandType == OperandType.InlineType || op.OperandType == OperandType.InlineTok)
            {
                tok = BitConverter.ToInt32(il, i);
            }
            if (op.OperandType == OperandType.InlineI8 || op.OperandType == OperandType.InlineR) size = 8;
            i += size;
            if (tok != -1)
            {
                string s;
                try { s = ResolveToken(tok); } catch { s = "0x" + tok.ToString("X8"); }
                yield return s;
            }
        }
    }

    static string ConstValue(FieldDefinition f)
    {
        var ch = f.GetDefaultValue();
        if (ch.IsNil) return "";
        var c = md.GetConstant(ch);
        var br = md.GetBlobReader(c.Value);
        switch (c.TypeCode)
        {
            case ConstantTypeCode.Boolean: return br.ReadBoolean().ToString();
            case ConstantTypeCode.Char: return br.ReadChar().ToString();
            case ConstantTypeCode.SByte: return br.ReadSByte().ToString();
            case ConstantTypeCode.Byte: return br.ReadByte().ToString();
            case ConstantTypeCode.Int16: return br.ReadInt16().ToString();
            case ConstantTypeCode.UInt16: return br.ReadUInt16().ToString();
            case ConstantTypeCode.Int32: return br.ReadInt32().ToString();
            case ConstantTypeCode.UInt32: return br.ReadUInt32().ToString();
            case ConstantTypeCode.Int64: return br.ReadInt64().ToString();
            case ConstantTypeCode.UInt64: return br.ReadUInt64().ToString();
            case ConstantTypeCode.Single: return br.ReadSingle().ToString();
            case ConstantTypeCode.Double: return br.ReadDouble().ToString();
            case ConstantTypeCode.String: return "\"" + br.ReadUTF16(br.Length) + "\"";
            default: return c.TypeCode.ToString();
        }
    }

    static void DumpType(TypeDefinitionHandle th, bool withIl)
    {
        var td = md.GetTypeDefinition(th);
        string full = TypeName(md, th);
        Console.WriteLine();
        Console.WriteLine("==== TYPE " + full + " : " + (td.BaseType.IsNil ? "(no base)" : EntityName(td.BaseType)) + " ====");
        var attrs = td.Attributes;
        Console.WriteLine("attrs: " + attrs);
        foreach (var fh in td.GetFields())
        {
            var f = md.GetFieldDefinition(fh);
            string ft = "";
            try { ft = f.DecodeSignature(tp, null); } catch { }
            string val = f.GetDefaultValue().IsNil ? "" : " = " + ConstValue(f);
            string rvaInfo = "";
            try
            {
                int rva = f.GetRelativeVirtualAddress();
                if (rva != 0)
                {
                    var block = pe.GetSectionData(rva);
                    int n = Math.Min(48, block.Length);
                    var bytes = block.GetContent(0, n).ToArray();
                    rvaInfo = " [RVA 0x" + rva.ToString("X") + " bytes: " + BitConverter.ToString(bytes) + "]";
                }
            }
            catch { }
            Console.WriteLine("  FIELD " + md.GetString(f.Name) + " : " + ft + val + rvaInfo);
        }
        foreach (var ph in td.GetProperties())
        {
            var p = md.GetPropertyDefinition(ph);
            string pt = "";
            try { pt = p.DecodeSignature(tp, null).ReturnType; } catch { }
            Console.WriteLine("  PROP " + md.GetString(p.Name) + " : " + pt);
        }
        foreach (var mh in td.GetMethods())
        {
            DumpMethod(th, mh, withIl, false);
        }
    }

    static void DumpMethod(TypeDefinitionHandle th, MethodDefinitionHandle mh, bool withIl, bool headerOnly)
    {
        var m = md.GetMethodDefinition(mh);
        string name = md.GetString(m.Name);
        string sig = "";
        try
        {
            var ms = m.DecodeSignature(tp, null);
            sig = ms.ReturnType + " " + name + "(" + string.Join(", ", ms.ParameterTypes) + ")";
        }
        catch { sig = "? " + name; }
        string flags = ((m.Attributes & MethodAttributes.Static) != 0 ? "static " : "") + ((m.Attributes & MethodAttributes.Virtual) != 0 ? "virtual " : "");
        Console.WriteLine("  METHOD [" + MetadataTokens.GetToken(mh).ToString("X8") + "] " + flags + sig);
        if (!withIl) return;
        try
        {
            var body = pe.GetMethodBody(m.RelativeVirtualAddress);
            var ilBytes = body.GetILBytes();
            string locals = "";
            try
            {
                if (!body.LocalSignature.IsNil)
                {
                    var ls = md.GetStandaloneSignature(body.LocalSignature);
                    var lt = ls.DecodeLocalSignature(tp, null);
                    locals = string.Join(", ", lt.Select((x, i) => i + ":" + x));
                }
            }
            catch { }
            Console.WriteLine("    locals: " + locals);
            Console.WriteLine("    maxstack=" + body.MaxStack + " codeSize=" + body.Size);
            Disassemble(ilBytes);
        }
        catch (Exception ex)
        {
            Console.WriteLine("    <no body: " + ex.Message + ">");
        }
    }

    static void Disassemble(byte[] il)
    {
        int i = 0;
        while (i < il.Length)
        {
            int off = i;
            int key = il[i++];
            if (key == 0xfe && i < il.Length) key = 0xfe00 | il[i++];
            OpCode op;
            if (!opcodes.TryGetValue(key, out op)) { Console.WriteLine("    IL_" + off.ToString("X4") + ": <unknown " + key.ToString("X2") + ">"); break; }
            string operand = "";
            try
            {
                switch (op.OperandType)
                {
                    case OperandType.InlineNone: break;
                    case OperandType.ShortInlineI: operand = ((sbyte)il[i++]).ToString(); break;
                    case OperandType.InlineI: operand = BitConverter.ToInt32(il, i).ToString(); i += 4; break;
                    case OperandType.InlineI8: operand = BitConverter.ToInt64(il, i).ToString(); i += 8; break;
                    case OperandType.ShortInlineR: operand = BitConverter.ToSingle(il, i).ToString("R"); i += 4; break;
                    case OperandType.InlineR: operand = BitConverter.ToDouble(il, i).ToString("R"); i += 8; break;
                    case OperandType.ShortInlineVar: operand = il[i++].ToString(); break;
                    case OperandType.InlineVar: operand = BitConverter.ToUInt16(il, i).ToString(); i += 2; break;
                    case OperandType.ShortInlineBrTarget: { int d = (sbyte)il[i++]; operand = "IL_" + (i + d).ToString("X4"); break; }
                    case OperandType.InlineBrTarget: { int d = BitConverter.ToInt32(il, i); i += 4; operand = "IL_" + (i + d).ToString("X4"); break; }
                    case OperandType.InlineSwitch:
                        {
                            int n = BitConverter.ToInt32(il, i); i += 4;
                            int baseOff = i + 4 * n;
                            var targets = new List<string>();
                            for (int k = 0; k < n; k++) { int d = BitConverter.ToInt32(il, i); i += 4; targets.Add("IL_" + (baseOff + d).ToString("X4")); }
                            operand = "(" + string.Join(", ", targets) + ")";
                            break;
                        }
                    case OperandType.InlineString:
                        {
                            int tok = BitConverter.ToInt32(il, i); i += 4;
                            var h = MetadataTokens.UserStringHandle(tok & 0xFFFFFF);
                            operand = "\"" + md.GetUserString(h).Replace("\n", "\\n").Replace("\r", "\\r") + "\"";
                            break;
                        }
                    case OperandType.InlineMethod:
                    case OperandType.InlineField:
                    case OperandType.InlineType:
                    case OperandType.InlineTok:
                        {
                            int tok = BitConverter.ToInt32(il, i); i += 4;
                            operand = ResolveToken(tok);
                            break;
                        }
                    case OperandType.InlineSig:
                        {
                            int tok = BitConverter.ToInt32(il, i); i += 4;
                            operand = "sig 0x" + tok.ToString("X8");
                            break;
                        }
                    default:
                        operand = "<?>";
                        break;
                }
            }
            catch (Exception ex)
            {
                Console.WriteLine("    IL_" + off.ToString("X4") + ": " + op.Name + " <decode error: " + ex.Message + ">");
                break;
            }
            Console.WriteLine("    IL_" + off.ToString("X4") + ": " + op.Name + (operand.Length > 0 ? " " + operand : ""));
        }
    }

    static string ResolveToken(int token)
    {
        try
        {
            var h = MetadataTokens.EntityHandle(token);
            return EntityName(h);
        }
        catch
        {
            try
            {
                return "\"" + md.GetUserString(MetadataTokens.UserStringHandle(token & 0xFFFFFF)) + "\"";
            }
            catch { return "0x" + token.ToString("X8"); }
        }
    }

    static string EntityName(EntityHandle h)
    {
        switch (h.Kind)
        {
            case HandleKind.TypeDefinition: return TypeName(md, (TypeDefinitionHandle)h);
            case HandleKind.TypeReference: return TypeName(md, (TypeReferenceHandle)h);
            case HandleKind.TypeSpecification:
                try { return md.GetTypeSpecification((TypeSpecificationHandle)h).DecodeSignature(tp, null); }
                catch { return "typespec"; }
            case HandleKind.FieldDefinition:
                {
                    var f = md.GetFieldDefinition((FieldDefinitionHandle)h);
                    return TypeName(md, f.GetDeclaringType()) + "." + md.GetString(f.Name);
                }
            case HandleKind.MethodDefinition:
                {
                    var m = md.GetMethodDefinition((MethodDefinitionHandle)h);
                    return TypeName(md, m.GetDeclaringType()) + "." + md.GetString(m.Name);
                }
            case HandleKind.MemberReference:
                {
                    var mr = md.GetMemberReference((MemberReferenceHandle)h);
                    string parent = EntityName(mr.Parent);
                    return parent + "." + md.GetString(mr.Name);
                }
            case HandleKind.MethodSpecification:
                {
                    var ms = md.GetMethodSpecification((MethodSpecificationHandle)h);
                    string baseName = EntityName(ms.Method);
                    try
                    {
                        var gargs = ms.DecodeSignature(tp, null);
                        return baseName + "<" + string.Join(", ", gargs) + ">";
                    }
                    catch { return baseName + "<>"; }
                }
            case HandleKind.StandaloneSignature:
                return "signature";
            default:
                return h.Kind + ":" + h.ToString();
        }
    }

    public static string TypeName(MetadataReader r, TypeDefinitionHandle h)
    {
        var td = r.GetTypeDefinition(h);
        string name = r.GetString(td.Name);
        var decl = td.GetDeclaringType();
        if (!decl.IsNil) return TypeName(r, decl) + "/" + name;
        string ns = r.GetString(td.Namespace);
        return string.IsNullOrEmpty(ns) ? name : ns + "." + name;
    }

    public static string TypeName(MetadataReader r, TypeReferenceHandle h)
    {
        var tr = r.GetTypeReference(h);
        string name = r.GetString(tr.Name);
        var scope = tr.ResolutionScope;
        if (!scope.IsNil)
        {
            if (scope.Kind == HandleKind.TypeReference)
            {
                return TypeName(r, (TypeReferenceHandle)scope) + "/" + name;
            }
        }
        string ns = r.GetString(tr.Namespace);
        return string.IsNullOrEmpty(ns) ? name : ns + "." + name;
    }

    static void BuildOpcodes()
    {
        opcodes = new Dictionary<int, OpCode>();
        foreach (var f in typeof(OpCodes).GetFields(BindingFlags.Public | BindingFlags.Static))
        {
            if (f.FieldType != typeof(OpCode)) continue;
            var op = (OpCode)f.GetValue(null);
            opcodes[((ushort)op.Value)] = op;
        }
    }
}
