//! Structured Renaissance source to the engine's fixed-size script rows.
use crate::operations::*;
use anyhow::{anyhow, ensure, Result};
use std::collections::BTreeMap;

#[derive(Debug)]
pub struct Compiled {
    pub bytes: Vec<u8>,
    pub source_lines: Vec<usize>,
    pub labels: BTreeMap<String, usize>,
}

#[derive(Clone, Copy, Debug)]
struct Token<'a> {
    text: &'a str,
    line: usize,
    col: usize,
}
impl Token<'_> {
    fn error(self, reason: impl std::fmt::Display) -> anyhow::Error {
        anyhow!("Line {}, column {}: {}", self.line, self.col, reason)
    }
    fn name(self) -> bool {
        self.text
            .as_bytes()
            .first()
            .is_some_and(|c| c.is_ascii_alphabetic() || *c == b'_')
    }
}
fn lex(s: &str) -> Result<Vec<Token<'_>>> {
    ensure!(s.len() <= 1024 * 1024, "Source exceeds 1 MiB");
    let (mut i, mut line, mut col) = (0, 1, 1);
    let b = s.as_bytes();
    let mut tokens = Vec::new();
    while i < b.len() {
        let start = i;
        let c = b[i];
        if c.is_ascii_whitespace() {
            if c == b'\n' {
                line += 1;
                col = 1;
            } else {
                col += 1;
            }
            i += 1;
            continue;
        }
        if b[i..].starts_with(b"//") {
            while i < b.len() && b[i] != b'\n' {
                i += 1;
                col += 1;
            }
            continue;
        }
        if c.is_ascii_alphanumeric() || c == b'_' {
            while i < b.len() && (b[i].is_ascii_alphanumeric() || b[i] == b'_') {
                i += 1;
            }
        } else if matches!(
            b.get(i..i + 2),
            Some(
                b"=="
                    | b"!="
                    | b"<="
                    | b">="
                    | b"&&"
                    | b"||"
                    | b"+="
                    | b"-="
                    | b"*="
                    | b"/="
                    | b"++"
                    | b"--"
            )
        ) {
            i += 2;
        } else if b"{}();,:+-*/=!<>".contains(&c) {
            i += 1;
        } else {
            return Err(anyhow!("Line {line}, column {col}: unexpected character"));
        }
        tokens.push(Token {
            text: &s[start..i],
            line,
            col,
        });
        col += i - start;
    }
    tokens.push(Token {
        text: "",
        line,
        col,
    });
    Ok(tokens)
}

struct Expr<'a> {
    at: Token<'a>,
    args: Vec<Expr<'a>>,
    call: bool,
}
impl Expr<'_> {
    fn literal(&self) -> Result<i64> {
        let s = self.at.text;
        if s == "-" && self.args.len() == 1 {
            return Ok(-self.args[0].literal()?);
        }
        if self.call || !self.args.is_empty() {
            return Err(self.at.error("Expected an integer"));
        }
        if let Some(hex) = s.strip_prefix("0x").or_else(|| s.strip_prefix("0X")) {
            i64::from_str_radix(hex, 16)
        } else {
            s.parse()
        }
        .map_err(|_| self.at.error("Expected an integer"))
    }
}
fn priority(s: &str) -> u8 {
    match s {
        "||" => 1,
        "&&" => 2,
        "==" | "!=" => 3,
        "<" | ">" | "<=" | ">=" => 4,
        "+" | "-" => 5,
        "*" | "/" => 6,
        _ => 0,
    }
}

#[derive(Clone, Copy)]
struct Value {
    ty: u8,
    n: i32,
    object: bool,
    temp: bool,
}
impl Value {
    fn number(ty: u8, n: i32) -> Self {
        Self {
            ty,
            n,
            object: false,
            temp: false,
        }
    }
    fn object(ty: u8, n: i32) -> Self {
        Self {
            object: true,
            ..Self::number(ty, n)
        }
    }
}
fn constant(n: i32) -> Value {
    Value::number(3, n)
}
fn object_name(s: &str) -> Option<u8> {
    Some(match s {
        "triggerer" => 0,
        "attachee" | "self" => 1,
        "current" => 10,
        "extra" => 12,
        "player" => 21,
        _ => return None,
    })
}

struct Simple<'a> {
    at: Token<'a>,
    op: &'a str,
    binding: Option<&'a str>,
    lhs: Expr<'a>,
    rhs: Option<Expr<'a>>,
}
enum Arm<'a> {
    Return(bool),
    Jump(&'a str),
    Action(Expr<'a>),
}

impl Expr<'_> {
    fn inline(&self) -> bool {
        if self.call {
            self.args.iter().all(Self::inline)
        } else {
            self.args.is_empty() || self.literal().is_ok()
        }
    }
}

struct Compiler<'a> {
    native_edit: bool,
    tokens: Vec<Token<'a>>,
    i: usize,
    out: Compiled,
    vars: Vec<(&'a str, i32)>,
    used: [bool; 10],
    labels: Vec<Option<usize>>,
    names: BTreeMap<&'a str, usize>,
    fix: Vec<(usize, usize, Token<'a>)>,
    loops: Vec<(usize, usize)>,
}

impl<'a> Compiler<'a> {
    fn peek(&self) -> Token<'a> {
        self.tokens[self.i]
    }
    fn take(&mut self, s: &str) -> bool {
        if self.peek().text != s {
            return false;
        }
        self.i += 1;
        true
    }
    fn expect(&mut self, s: &str) -> Result<()> {
        ensure!(self.take(s), self.peek().error(format!("Expected '{s}'")));
        Ok(())
    }
    fn ident(&mut self) -> Result<&'a str> {
        let t = self.peek();
        ensure!(t.name(), t.error("Expected an identifier"));
        self.i += 1;
        Ok(t.text)
    }
    fn expr(&mut self, min: u8, depth: u32) -> Result<Expr<'a>> {
        let at = self.peek();
        ensure!(depth < 100, at.error("Expression too deep"));
        let mut left = if self.take("(") {
            let v = self.expr(1, depth + 1)?;
            self.expect(")")?;
            v
        } else if self.take("!") || self.take("-") {
            Expr {
                at,
                args: vec![self.expr(7, depth + 1)?],
                call: false,
            }
        } else {
            ensure!(
                at.name() || at.text.as_bytes().first().is_some_and(u8::is_ascii_digit),
                at.error("Expected an expression")
            );
            self.i += 1;
            let call = at.name() && self.take("(");
            let mut args = Vec::new();
            if call && !self.take(")") {
                loop {
                    args.push(self.expr(1, depth + 1)?);
                    if !self.take(",") {
                        break;
                    }
                }
                self.expect(")")?;
            }
            Expr { at, args, call }
        };
        let mut chain = 0;
        while priority(self.peek().text) >= min {
            let at = self.peek();
            chain += 1;
            ensure!(depth + chain < 100, at.error("Expression too deep"));
            self.i += 1;
            let rhs = self.expr(priority(at.text) + 1, depth + chain)?;
            left = Expr {
                at,
                args: vec![left, rhs],
                call: false,
            };
        }
        Ok(left)
    }
    fn local(&mut self, at: Token) -> Result<i32> {
        let slot = self
            .used
            .iter()
            .position(|v| !*v)
            .ok_or_else(|| at.error("No free local among ten slots"))?;
        self.used[slot] = true;
        Ok(slot as i32)
    }
    fn release(&mut self, v: Value) {
        if v.temp {
            self.used[v.n as usize] = false;
        }
    }
    fn leave(&mut self, len: usize) {
        for (_, slot) in self.vars.drain(len..) {
            self.used[slot as usize] = false;
        }
    }
    fn mark(&mut self, id: usize, at: Token) -> Result<()> {
        ensure!(self.labels[id].is_none(), at.error("Duplicate label"));
        self.labels[id] = Some(self.out.source_lines.len());
        Ok(())
    }
    fn target(&mut self) -> usize {
        let i = self.labels.len();
        self.labels.push(None);
        i
    }
    fn row(&mut self, at: Token) -> Result<usize> {
        ensure!(
            self.out.source_lines.len() < 20001,
            at.error("Script is too large")
        );
        let start = self.out.bytes.len();
        self.out.bytes.resize(start + 132, 0);
        self.out.source_lines.push(at.line);
        Ok(start)
    }
    fn put(&mut self, at: usize, n: i32) {
        self.out.bytes[at..at + 4].copy_from_slice(&n.to_le_bytes());
    }
    fn operation(&mut self, start: usize, op: usize, mask: u8, values: &[Value]) {
        self.put(start, op as i32);
        for (i, v) in (0..8).filter(|i| mask & (1 << i) != 0).zip(values) {
            self.out.bytes[start + 4 + i] = v.ty;
            self.put(start + 12 + 4 * i, v.n);
            self.release(*v);
        }
    }
    fn action(&mut self, at: Token, op: usize, values: &[Value]) -> Result<()> {
        let start = self.row(at)?;
        self.operation(start + 44, op, ACTION_MASKS[op], values);
        Ok(())
    }
    fn fixup(&mut self, row: usize, id: usize, at: Token<'a>) {
        self.operation(row, 3, ACTION_MASKS[3], &[constant(0)]);
        self.fix.push((row + 12, id, at));
    }
    fn jump(&mut self, id: usize, at: Token<'a>) -> Result<()> {
        let row = self.row(at)?;
        self.fixup(row + 44, id, at);
        Ok(())
    }

    fn value(&mut self, e: &Expr<'a>) -> Result<Value> {
        let t = e.at;
        let s = t.text;
        if e.call {
            let args = &e.args;
            let single = match s {
                "global" => Some((1, 2000)),
                "flag" => Some((4, 3200)),
                "counter" => Some((0, 4)),
                _ => None,
            };
            if let Some((ty, max)) = single {
                ensure!(args.len() == 1, t.error("Expected one index"));
                let n = args[0].literal()?;
                ensure!((0..max).contains(&n), t.error("Index outside engine range"));
                return Ok(Value::number(ty, n as i32));
            }
            ensure!(
                args.len() == 2,
                t.error("Expected two arguments for this operand")
            );
            let n = args[1].literal()?;
            return match s {
                "object" => {
                    let k = args[0].literal()?;
                    ensure!(
                        (self.native_edit && u8::try_from(k).is_ok() && i32::try_from(n).is_ok())
                            || (0..24).contains(&k)
                                && (0..=i32::MAX as i64).contains(&n)
                                && (k != 11 || n < 10),
                        t.error("Invalid object focus")
                    );
                    Ok(Value::object(k as u8, n as i32))
                }
                "pc_var" | "pc_flag" => {
                    let focus = self.value(&args[0])?;
                    ensure!(
                        focus.object
                            && (0..=65535).contains(&n)
                            && (focus.ty != 11 || focus.n == 0),
                        t.error("Invalid PC variable")
                    );
                    Ok(Value::number(
                        if s == "pc_var" { 5 } else { 6 },
                        (i32::from(focus.ty) << 16) | n as i32,
                    ))
                }
                "raw" => {
                    let ty = args[0].literal()?;
                    ensure!((0..=255).contains(&ty), t.error("Invalid raw type"));
                    Ok(Value::number(
                        ty as u8,
                        i32::try_from(n).map_err(|_| t.error("Invalid raw value"))?,
                    ))
                }
                _ => Err(t.error(format!("Unknown operand {s}"))),
            };
        }
        let negative = s == "-" && e.args.len() == 1;
        if s.as_bytes()[0].is_ascii_digit()
            || negative && e.args[0].at.text.as_bytes()[0].is_ascii_digit()
        {
            return Ok(constant(
                i32::try_from(e.literal()?)
                    .map_err(|_| t.error("Integer outside signed 32-bit range"))?,
            ));
        }
        if matches!(s, "true" | "false") {
            return Ok(constant((s == "true") as i32));
        }
        if let Some(ty) = object_name(s) {
            return Ok(Value::object(ty, 0));
        }
        if let Some((_, r)) = self.vars.iter().find(|(k, _)| *k == s) {
            return Ok(Value::number(2, *r));
        }
        if matches!(s, "+" | "-" | "*") {
            let a = if negative {
                constant(0)
            } else {
                self.value(&e.args[0])?
            };
            let b = self.value(e.args.last().unwrap())?;
            ensure!(
                !a.object && !b.object,
                t.error("Arithmetic requires numbers")
            );
            let r = self.local(t)?;
            let mut out = Value::number(2, r);
            self.action(
                t,
                match s {
                    "+" => 11,
                    "-" => 12,
                    _ => 13,
                },
                &[out, a, b],
            )?;
            out.temp = true;
            return Ok(out);
        }
        ensure!(
            s != "/",
            t.error("Division is unavailable in the original runtime")
        );
        Err(t.error(format!("Unknown value {s}")))
    }

    fn call(&mut self, e: &Expr<'a>, condition: bool) -> Result<(usize, Vec<Value>)> {
        ensure!(e.call, e.at.error("Expected a native function call"));
        let (names, masks): (&[&str], &[u8]) = if condition {
            (&CONDITIONS, &CONDITION_MASKS)
        } else {
            (&ACTIONS, &ACTION_MASKS)
        };
        let name = e.at.text;
        let op = names
            .iter()
            .position(|k| *k == name || k[4..].to_ascii_lowercase() == name)
            .ok_or_else(|| e.at.error(format!("Unknown native operation {name}")))?;
        let arity = masks[op].count_ones() as usize;
        ensure!(
            e.args.len() == arity,
            e.at.error(format!("Expected {arity} arguments for {name}"))
        );
        let args = e
            .args
            .iter()
            .map(|arg| self.value(arg))
            .collect::<Result<Vec<_>>>()?;
        Ok((op, args))
    }
    fn branch(&mut self, e: &Expr<'a>, mut yes: usize, mut no: usize) -> Result<()> {
        let at = e.at;
        let (op, args) = match at.text {
            "!" => return self.branch(&e.args[0], no, yes),
            "&&" | "||" => {
                let next = self.target();
                if at.text == "&&" {
                    self.branch(&e.args[0], next, no)?;
                } else {
                    self.branch(&e.args[0], yes, next)?;
                }
                self.mark(next, at)?;
                return self.branch(&e.args[1], yes, no);
            }
            "true" => return self.jump(yes, at),
            "false" => return self.jump(no, at),
            s @ ("==" | "!=" | "<" | "<=" | ">" | ">=") => {
                let mut a = self.value(&e.args[0])?;
                let mut b = self.value(&e.args[1])?;
                ensure!(
                    !a.object && !b.object,
                    at.error("Numeric comparison requires numbers")
                );
                if matches!(s, ">=" | "<") {
                    std::mem::swap(&mut a, &mut b);
                }
                if matches!(s, "!=" | "<" | ">") {
                    std::mem::swap(&mut yes, &mut no);
                }
                (if matches!(s, "==" | "!=") { 4 } else { 5 }, vec![a, b])
            }
            s if e.call && !matches!(s, "flag" | "global" | "counter" | "pc_var" | "pc_flag") => {
                self.call(e, true)?
            }
            _ => {
                std::mem::swap(&mut yes, &mut no);
                (4, vec![self.value(e)?, constant(0)])
            }
        };
        let row = self.row(at)?;
        self.operation(row, op, CONDITION_MASKS[op], &args);
        self.fixup(row + 44, yes, at);
        self.fixup(row + 88, no, at);
        Ok(())
    }

    fn simple(&mut self) -> Result<Simple<'a>> {
        let at = self.peek();
        let binding = if self.take("let") {
            let id = self.ident()?;
            self.expect("=")?;
            Some(id)
        } else {
            None
        };
        let lhs = self.expr(1, 0)?;
        let s = self.peek().text;
        let (op, rhs) =
            if binding.is_none() && matches!(s, "=" | "+=" | "-=" | "*=" | "/=" | "++" | "--") {
                self.i += 1;
                (
                    s,
                    if matches!(s, "++" | "--") {
                        None
                    } else {
                        Some(self.expr(1, 0)?)
                    },
                )
            } else {
                ("", None)
            };
        Ok(Simple {
            at,
            binding,
            lhs,
            op,
            rhs,
        })
    }

    fn emit(&mut self, s: Simple<'a>) -> Result<()> {
        let t = s.at;
        if let Some(name) = s.binding {
            ensure!(
                !self.vars.iter().any(|(v, _)| *v == name)
                    && object_name(name).is_none()
                    && !matches!(name, "true" | "false"),
                t.error(format!("Duplicate or reserved name {name}"))
            );
            let value = self.value(&s.lhs)?;
            ensure!(
                !value.object,
                t.error("A local variable must store a number")
            );
            let slot = self.local(t)?;
            self.vars.push((name, slot));
            return self.action(t, 10, &[Value::number(2, slot), value]);
        }
        if s.op.is_empty() {
            let (op, args) = self.call(&s.lhs, false)?;
            ensure!(
                self.native_edit || op != 14,
                t.error("Division is unavailable in the original runtime")
            );
            ensure!(
                self.native_edit || !matches!(op, 3 | 18..=20),
                t.error("Use a loop or a named goto")
            );
            return self.action(t, op, &args);
        }
        ensure!(
            s.op != "/=",
            t.error("Division is unavailable in the original runtime")
        );
        let lhs = self.value(&s.lhs)?;
        ensure!(
            !lhs.temp && !lhs.object && matches!(lhs.ty,0..=2|4..=6),
            t.error("Invalid assignment target")
        );
        let rhs = match s.rhs {
            Some(e) => self.value(&e)?,
            None => constant(1),
        };
        ensure!(!rhs.object, t.error("Assignment requires a number"));
        if s.op == "=" {
            self.action(t, 10, &[lhs, rhs])
        } else {
            self.action(
                t,
                match s.op {
                    "+=" | "++" => 11,
                    "*=" => 13,
                    _ => 12,
                },
                &[lhs, lhs, rhs],
            )
        }
    }
    fn block(&mut self, depth: u32) -> Result<()> {
        self.expect("{")?;
        let n = self.vars.len();
        while !self.take("}") {
            self.statement(depth + 1)?;
        }
        self.leave(n);
        Ok(())
    }
    // Only fold a single native action per arm. Parse without emitting
    // anything until we know the entire conditional fits in one row.
    fn arm(&mut self) -> Option<Arm<'a>> {
        self.expect("{").ok()?;
        let arm = if self.take("return") {
            Arm::Return(self.take("default"))
        } else if self.take("goto") {
            Arm::Jump(self.ident().ok()?)
        } else {
            let action = self.expr(1, 0).ok()?;
            if !action.call || !action.inline() {
                return None;
            }
            Arm::Action(action)
        };
        self.expect(";").ok()?;
        self.expect("}").ok()?;
        Some(arm)
    }

    fn label_id(&mut self, name: &'a str) -> usize {
        if let Some(&id) = self.names.get(name) {
            return id;
        }
        let id = self.target();
        self.names.insert(name, id);
        id
    }

    fn compact_if(&mut self, t: Token<'a>, e: &Expr<'a>) -> Result<bool> {
        if !(e.at.text == "true" && !e.call
            || e.call
                && e.inline()
                && CONDITIONS
                    .iter()
                    .any(|name| *name == e.at.text || name[4..].eq_ignore_ascii_case(e.at.text)))
        {
            return Ok(false);
        }
        let Some(yes) = self.arm() else {
            return Ok(false);
        };
        let no = if self.take("else") {
            let Some(no) = self.arm() else {
                return Ok(false);
            };
            Some(no)
        } else {
            None
        };
        let row = self.row(t)?;
        if e.call {
            let (op, args) = self.call(e, true)?;
            self.operation(row, op, CONDITION_MASKS[op], &args);
        }
        for (start, arm) in [(row + 44, Some(yes)), (row + 88, no)] {
            match arm {
                Some(Arm::Return(default)) => {
                    self.operation(start, if default { 2 } else { 1 }, 0, &[])
                }
                Some(Arm::Jump(name)) => {
                    let id = self.label_id(name);
                    self.fixup(start, id, t);
                }
                Some(Arm::Action(a)) => {
                    let (op, args) = self.call(&a, false)?;
                    self.operation(start, op, ACTION_MASKS[op], &args);
                }
                None => {}
            }
        }
        Ok(true)
    }

    fn statement(&mut self, depth: u32) -> Result<()> {
        let t = self.peek();
        ensure!(depth < 100, t.error("Block nesting too deep"));
        match t.text {
            "if" => {
                self.i += 1;
                self.expect("(")?;
                let e = self.expr(1, 0)?;
                self.expect(")")?;
                if self.native_edit {
                    let start = self.i;
                    if self.compact_if(t, &e)? {
                        return Ok(());
                    }
                    self.i = start;
                }
                let (yes, no, end) = (self.target(), self.target(), self.target());
                self.branch(&e, yes, no)?;
                self.mark(yes, t)?;
                self.block(depth)?;
                self.jump(end, t)?;
                self.mark(no, t)?;
                if self.take("else") {
                    if self.peek().text == "if" {
                        self.statement(depth + 1)?;
                    } else {
                        self.block(depth)?;
                    }
                }
                self.mark(end, t)
            }
            "while" | "for" => {
                self.i += 1;
                self.expect("(")?;
                let n = self.vars.len();
                let for_loop = t.text == "for";
                if for_loop && !self.take(";") {
                    let init = self.simple()?;
                    self.emit(init)?;
                    self.expect(";")?;
                }
                let (test, body, step, end) =
                    (self.target(), self.target(), self.target(), self.target());
                self.mark(test, t)?;
                if for_loop && self.take(";") {
                    self.jump(body, t)?;
                } else {
                    let e = self.expr(1, 0)?;
                    self.branch(&e, body, end)?;
                    if for_loop {
                        self.expect(";")?;
                    }
                }
                let update = if for_loop && self.peek().text != ")" {
                    Some(self.simple()?)
                } else {
                    None
                };
                self.expect(")")?;
                self.mark(body, t)?;
                self.loops.push((end, step));
                self.block(depth)?;
                self.loops.pop();
                self.mark(step, t)?;
                if let Some(update) = update {
                    self.emit(update)?;
                }
                self.jump(test, t)?;
                self.mark(end, t)?;
                self.leave(n);
                Ok(())
            }
            "break" | "continue" => {
                self.i += 1;
                self.expect(";")?;
                let &(end, step) = self
                    .loops
                    .last()
                    .ok_or_else(|| t.error("Expected a loop"))?;
                self.jump(if t.text == "break" { end } else { step }, t)
            }
            "return" => {
                self.i += 1;
                let default = self.take("default");
                self.expect(";")?;
                self.action(t, if default { 2 } else { 1 }, &[])
            }
            "goto" | "label" => {
                self.i += 1;
                let name = self.ident()?;
                let id = self.label_id(name);
                if t.text == "goto" {
                    self.expect(";")?;
                    self.jump(id, t)
                } else {
                    self.expect(":")?;
                    self.mark(id, t)
                }
            }
            _ => {
                let simple = self.simple()?;
                self.expect(";")?;
                self.emit(simple)
            }
        }
    }
}

pub fn compile(source: &str, header: &[u8]) -> Result<Compiled> {
    build(source, header, None)
}

/// Compile a native reconstruction without introducing a trailing instruction
/// or expanding ordinary one-row conditionals. Keep legacy local slots live.
pub fn compile_edit(source: &str, header: &[u8], reserved: [bool; 10]) -> Result<Compiled> {
    build(source, header, Some(reserved))
}

fn build(source: &str, header: &[u8], reserved: Option<[bool; 10]>) -> Result<Compiled> {
    let mut bytes = vec![0; 64];
    let len = header.len().min(52);
    bytes[..len].copy_from_slice(&header[..len]);
    let mut c = Compiler {
        tokens: lex(source)?,
        i: 0,
        vars: Vec::new(),
        native_edit: reserved.is_some(),
        used: reserved.unwrap_or_default(),
        labels: Vec::new(),
        names: BTreeMap::new(),
        fix: Vec::new(),
        loops: Vec::new(),
        out: Compiled {
            bytes,
            source_lines: Vec::new(),
            labels: BTreeMap::new(),
        },
    };
    while !c.peek().text.is_empty() {
        c.statement(0)?;
    }
    if !c.native_edit
        || c.fix
            .iter()
            .any(|(_, id, _)| c.labels[*id] == Some(c.out.source_lines.len()))
    {
        c.action(c.peek(), 1, &[])?;
    }
    for (offset, label, at) in std::mem::take(&mut c.fix) {
        let addr = c.labels[label].ok_or_else(|| at.error("Unknown goto label"))?;
        c.put(offset, addr as i32);
    }
    let count = c.out.source_lines.len() as i32;
    c.put(52, count);
    c.put(56, count);
    for (name, id) in c.names {
        c.out.labels.insert(name.to_string(), c.labels[id].unwrap());
    }
    crate::native::inspect_script(&c.out.bytes)?;
    Ok(c.out)
}

/// Patch only literal line arguments, leaving layout and comments intact.
/// Compare the entire compiled result against the intended binary change.
pub fn rewrite_calls(source: &str, expected: &crate::native::Script) -> Result<String> {
    use crate::native::Script;
    let before = Script::parse(&compile(source, &[])?.bytes)?;
    let tokens = lex(source)?;
    let mut calls = tokens.windows(2).enumerate().filter(|(_, pair)| {
        pair[1].text == "("
            && [7, 54, 55].iter().any(|&i| {
                pair[0].text == ACTIONS[i] || pair[0].text == ACTIONS[i][4..].to_ascii_lowercase()
            })
    });
    let mut patches = vec![];
    for row in 0..before.rows.len() {
        let old = before.operation(row, 1)?;
        if !matches!(old.opcode, 7 | 54 | 55) {
            continue;
        }
        let (start, _) = calls
            .next()
            .ok_or_else(|| anyhow!("Cannot locate call at row {row}"))?;
        let new = expected.operation(row, 1)?;
        if old == new {
            continue;
        }
        let mut depth = 0;
        let mut args = tokens[start + 2..].iter();
        for token in args.by_ref() {
            match token.text {
                "(" => depth += 1,
                ")" => depth -= 1,
                "," if depth == 0 => break,
                _ => {}
            }
        }
        let line = args
            .next()
            .ok_or_else(|| anyhow!("Missing line argument"))?;
        ensure!(
            args.next().is_some_and(|t| t.text == ",")
                && line.text.as_bytes().first().is_some_and(u8::is_ascii_digit),
            line.error("Use a literal script line")
        );
        let offset = line.text.as_ptr() as usize - source.as_ptr() as usize;
        patches.push((offset..offset + line.text.len(), new.values[1]));
    }
    let mut out = source.to_owned();
    for (range, value) in patches.into_iter().rev() {
        out.replace_range(range, &value.to_string());
    }
    ensure!(
        compile(&out, &[])?.bytes == expected.bytes()?,
        "Cannot safely relocate source calls"
    );
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::native::Script;
    #[test]
    fn branch_labels_masks_and_local_scopes() -> Result<()> {
        let compiled = compile(
            "let n=0; for(let i=0;i<5;i++){if(i==2){continue;} n+=i;} label end: return default;",
            &[],
        )?;
        let script = Script::parse(&compiled.bytes)?;
        assert_eq!(script.rows.len(), compiled.source_lines.len());
        assert_eq!(script.operation(2, 0)?.opcode, 5);
        assert_eq!(
            script.operation(2, 1)?.values[0],
            compiled.labels["end"] as i32
        );
        assert_eq!(script.operation(2, 2)?.values[0], 3);
        assert_eq!(script.operation(4, 1)?.values[0], 7);
        let src="pc_var(player, 8) = 3; pc_flag(self, 2) = 1; call_script_in(40000,2,triggerer,self,5); return;";
        let s = Script::parse(&compile(src, &[])?.bytes)?;
        assert_eq!(s.operation(0, 1)?.values[0], (21 << 16) | 8);
        assert_eq!(s.operation(1, 1)?.types[0], 6);
        let op = s.operation(2, 1)?;
        assert_eq!(op.opcode, 54);
        assert_eq!(&op.types[..5], &[3, 3, 0, 1, 3]);
        assert_eq!(op.values[4], 5);
        Ok(())
    }
    #[test]
    fn invalid_source_and_explicit_limits() {
        for src in [
            "let n=4;n/=2;",
            "break;",
            "goto unknown;",
            "label a:label a:",
            "let self=0;",
            "flag(3200)=1;",
            "let x=2147483648;",
            "let n=0; n=player;",
            "counter(-1)=1;",
            "if (true) {",
            "if( ){ }",
            "let n=;",
            "global(1)=3/1;",
        ] {
            let err = compile(src, &[]).unwrap_err().to_string();
            assert!(err.contains("column"), "{src} {err}");
        }
        assert!(compile(
            "let x=-2147483648; if (!flag(2) || x==0 && true) { x++; }",
            &[]
        )
        .is_ok());
    }
    #[test]
    fn shipped_examples() -> Result<()> {
        let demo = compile(
            include_str!("../../../examples/scripts/49001_reward_keeper.wscript"),
            &[],
        )?;
        assert_eq!(demo.labels["reward"], 2);
        compile(
            include_str!("../../../examples/scripts/49000_reward_chest.wscript"),
            &[],
        )?;
        compile(
            include_str!("../../../tutorial/guide/48874_guide.wscript"),
            &[],
        )?;
        Ok(())
    }
}
