import sys
from datetime import datetime
from typing import Optional

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

import typer
from rich import print as rprint
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn
from rich.table import Table

from controller import PostTrackerController


app = typer.Typer(
    name="post-tracker",
    help="📦 多平台内容源更新追踪与本地搜索工具",
    add_completion=False,
)
console = Console()
stderr_console = Console(stderr=True)
controller = PostTrackerController()


@app.command("add")
def add(
    source_input: str = typer.Argument(..., help="内容源主页 URL、订阅地址或平台唯一名称"),
    platform: str = typer.Option("patreon", "--platform", "-p", help="平台，当前主流程支持: patreon/rss"),
    credential: Optional[str] = typer.Option(None, "--credential", help="平台凭据，例如 Patreon Cookie"),
):
    """添加内容源。"""
    with console.status("[bold green]正在解析内容源...[/bold green]"):
        try:
            source_info = controller.add_source(source_input, platform, credential)
            console.print(Panel(
                f"[bold green]成功订阅内容源！[/bold green]\n\n"
                f"📌 [bold]名称[/bold]: {source_info['name']}\n"
                f"🆔 [bold]ID[/bold]: {source_info['id']}\n"
                f"🌐 [bold]平台[/bold]: {source_info['platform']}\n"
                f"🏷️ [bold]类型[/bold]: {source_info.get('source_type', 'unknown')}\n"
                f"🔗 [bold]主页[/bold]: {source_info['url']}",
                title="订阅成功",
                border_style="green",
            ))
            rprint("[yellow]提示: 新添加的内容源还没有更新项数据，请运行 post-tracker sync 同步。[/yellow]")
        except Exception as e:
            stderr_console.print(f"[bold red]添加失败:[/bold red] {e}")


@app.command("list")
def list_sources():
    """列出所有已订阅的内容源。"""
    sources = controller.list_sources()
    if not sources:
        rprint("[yellow]目前还没有订阅任何内容源。[/yellow]")
        return

    table = Table(title="已订阅内容源", border_style="blue", show_header=True, header_style="bold magenta")
    table.add_column("名称", style="cyan")
    table.add_column("平台", style="green")
    table.add_column("类型", style="yellow")
    table.add_column("Source ID", style="dim")
    table.add_column("主页链接", style="link blue")
    table.add_column("上次同步", style="yellow")

    for source in sources:
        sync_time = source.get("last_sync_time")
        if sync_time:
            try:
                dt = datetime.fromisoformat(sync_time.replace("Z", "+00:00"))
                sync_time_str = dt.strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                sync_time_str = sync_time
        else:
            sync_time_str = "从未同步"

        table.add_row(
            source["name"],
            source["platform"],
            source.get("source_type", "-"),
            source["id"],
            source["url"],
            sync_time_str,
        )

    console.print(table)


@app.command("sync")
def sync(
    source_id: Optional[str] = typer.Option(None, "--source", "-s", help="仅同步指定 Source ID，为空则同步全部")
):
    """同步内容源的新更新项到本地数据库。"""
    sources = controller.list_sources()
    if not sources:
        rprint("[yellow]没有订阅任何内容源，无需同步。[/yellow]")
        return

    if source_id:
        target = [source for source in sources if source["id"] == source_id]
        if not target:
            stderr_console.print(f"[bold red]未找到 Source ID: {source_id}[/bold red]")
            return
        sources_to_sync = target
    else:
        sources_to_sync = sources

    rprint(f"[cyan]开始同步，共 {len(sources_to_sync)} 个内容源...[/cyan]\n")
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        overall_task = progress.add_task("[bold blue]总体进度[/bold blue]", total=len(sources_to_sync))
        for source in sources_to_sync:
            sid = source["id"]
            name = source["name"]
            progress.update(overall_task, description=f"正在同步 [bold]{name}[/bold]...")
            result = controller.sync_items(sid).get(sid, {})
            if result.get("status") == "success":
                count = result.get("new_items_count", 0)
                rprint(f"  [green]成功[/green] | [bold]{name}[/bold]: 同步了 {count} 条更新项")
            else:
                rprint(f"  [red]失败[/red] | [bold]{name}[/bold]: {result.get('error', '未知错误')}")
            progress.advance(overall_task)

    rprint("\n[bold green]同步完毕！[/bold green]")


@app.command("search")
def search(
    query: Optional[str] = typer.Option(None, "--query", "-q", help="搜索关键词"),
    source_id: Optional[str] = typer.Option(None, "--source", "-s", help="筛选指定 Source ID"),
    platform: Optional[str] = typer.Option(None, "--platform", "-p", help="筛选平台"),
    start: Optional[str] = typer.Option(None, "--start", help="发布时间起始日期，格式: YYYY-MM-DD"),
    end: Optional[str] = typer.Option(None, "--end", help="发布时间结束日期，格式: YYYY-MM-DD"),
    limit: int = typer.Option(50, "--limit", "-l", help="最大显示条数"),
    show_thumb: bool = typer.Option(False, "--show-thumb", help="显示缩略图链接"),
):
    """本地搜索更新项。"""
    with console.status("[bold green]正在检索本地数据库...[/bold green]"):
        try:
            result = controller.search_items(
                query_str=query,
                source_id=source_id,
                platform=platform,
                start_date=start,
                end_date=end,
                limit=limit,
            )
            items = result["data"]
            total = result["total"]
        except Exception as e:
            stderr_console.print(f"[bold red]搜索执行出错:[/bold red] {e}")
            return

    if not items:
        rprint("[yellow]没有匹配的检索结果。[/yellow]")
        return

    table = Table(title=f"搜索结果 (共 {total} 条)", border_style="blue", show_header=True, header_style="bold magenta")
    table.add_column("发布时间", style="yellow")
    table.add_column("内容源", style="cyan")
    table.add_column("标题", style="bold white")
    table.add_column("标签", style="green")
    table.add_column("URL", style="link blue")
    if show_thumb:
        table.add_column("缩略图 URL", style="dim")

    for item in items:
        pub_time = item["published_at"]
        try:
            dt = datetime.fromisoformat(pub_time.replace("Z", "+00:00"))
            pub_time_str = dt.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            pub_time_str = pub_time

        row = [
            pub_time_str,
            item.get("source_name") or "-",
            item["title"],
            item.get("tags") or "-",
            item["url"],
        ]
        if show_thumb:
            row.append(item.get("thumbnail_url") or "-")
        table.add_row(*row)

    console.print(table)


@app.command("delete")
def delete(
    source_id: str = typer.Argument(..., help="要取消订阅的 Source ID")
):
    """取消订阅内容源并清空其所有本地更新项数据。"""
    confirm = typer.confirm(f"确定取消订阅 Source '{source_id}' 并删除其所有本地更新项吗？此操作不可逆。")
    if not confirm:
        rprint("[yellow]已取消操作。[/yellow]")
        return

    try:
        if controller.delete_source(source_id):
            console.print("[bold green]已成功取消订阅该内容源并清空本地数据。[/bold green]")
        else:
            stderr_console.print(f"[bold red]未找到 Source ID: {source_id}[/bold red]")
    except Exception as e:
        stderr_console.print(f"[bold red]取消订阅失败：[/bold red] {e}")


if __name__ == "__main__":
    app()
