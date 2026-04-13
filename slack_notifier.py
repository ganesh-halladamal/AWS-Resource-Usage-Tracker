"""
Slack notification system for AWS Resource Usage Tracker.
"""

import os
import json
import logging
from typing import Dict, List, Any, Optional
import requests
from datetime import datetime


class SlackNotifier:
    """Notifier for sending alerts to Slack via Incoming Webhooks."""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.webhook_url = os.getenv('SLACK_WEBHOOK_URL')
        self.channel = os.getenv('SLACK_CHANNEL', '#aws-alerts')
        self.username = os.getenv('SLACK_USERNAME', 'AWS Resource Tracker')
        self.icon_emoji = os.getenv('SLACK_ICON_EMOJI', ':aws:')
        
        # Alert thresholds
        self.max_alerts_per_message = int(os.getenv('MAX_ALERTS_PER_MESSAGE', '50'))
        self.send_summary_only = os.getenv('SEND_SUMMARY_ONLY', 'false').lower() == 'true'
    
    def _is_configured(self) -> bool:
        """Check if Slack webhook is properly configured."""
        return bool(self.webhook_url)
    
    def _format_slack_message(self, findings: Dict[str, Any]) -> Dict[str, Any]:
        """Format findings into a Slack message."""
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')
        summary = findings['summary']
        
        # Create message header
        message = {
            "channel": self.channel,
            "username": self.username,
            "icon_emoji": self.icon_emoji,
            "attachments": []
        }
        
        # Summary attachment
        color = self._get_summary_color(summary)
        summary_attachment = {
            "color": color,
            "title": "AWS Resource Usage Report",
            "fields": [
                {
                    "title": "Scan Time",
                    "value": timestamp,
                    "short": True
                },
                {
                    "title": "Regions Scanned",
                    "value": ", ".join(findings['regions'].keys()),
                    "short": True
                },
                {
                    "title": "Unused Resources",
                    "value": str(summary['unused']),
                    "short": True
                },
                {
                    "title": "Underutilized Resources",
                    "value": str(summary['underutilized']),
                    "short": True
                },
                {
                    "title": "Active Resources",
                    "value": str(summary['active']),
                    "short": True
                },
                {
                    "title": "Potential Monthly Savings",
                    "value": f"${summary['total_cost_savings']:.2f}",
                    "short": True
                }
            ],
            "footer": "AWS Resource Usage Tracker",
            "ts": datetime.now().timestamp()
        }
        
        message["attachments"].append(summary_attachment)
        
        # Add detailed resource information if not summary-only mode
        if not self.send_summary_only:
            resource_attachments = self._create_resource_attachments(findings)
            message["attachments"].extend(resource_attachments)
        
        return message
    
    def _get_summary_color(self, summary: Dict[str, Any]) -> str:
        """Get color for summary attachment based on findings."""
        total_issues = summary['unused'] + summary['underutilized']
        
        if total_issues == 0:
            return "good"  # Green
        elif total_issues <= 5:
            return "warning"  # Yellow
        else:
            return "danger"  # Red
    
    def _create_resource_attachments(self, findings: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Create detailed attachments for each resource type."""
        attachments = []
        alert_count = 0
        
        for region, region_data in findings['regions'].items():
            if 'error' in region_data:
                # Add error attachment
                error_attachment = {
                    "color": "danger",
                    "title": f"Error in {region}",
                    "text": region_data['error'],
                    "mrkdwn_in": ["text"]
                }
                attachments.append(error_attachment)
                alert_count += 1
                continue
            
            # Process each resource type
            resource_types = [
                ('ec2_instances', 'EC2 Instances', ':computer:'),
                ('ebs_volumes', 'EBS Volumes', ':disk:'),
                ('elastic_ips', 'Elastic IPs', ':globe_with_meridians:')
            ]
            
            for resource_key, resource_name, emoji in resource_types:
                resources = region_data.get(resource_key, [])
                
                # Filter only unused and underutilized resources
                problematic_resources = [
                    r for r in resources 
                    if r.get('status') in ['unused', 'underutilized']
                ]
                
                if problematic_resources and alert_count < self.max_alerts_per_message:
                    attachment = self._create_resource_attachment(
                        region, resource_name, emoji, problematic_resources
                    )
                    attachments.append(attachment)
                    alert_count += len(problematic_resources)
                    
                    # Stop if we've reached the maximum number of alerts
                    if alert_count >= self.max_alerts_per_message:
                        break
            
            if alert_count >= self.max_alerts_per_message:
                break
        
        # Add truncation notice if needed
        if alert_count >= self.max_alerts_per_message:
            truncation_attachment = {
                "color": "warning",
                "text": f"Showing first {self.max_alerts_per_message} alerts. Check the full report for complete details.",
                "mrkdwn_in": ["text"]
            }
            attachments.append(truncation_attachment)
        
        return attachments
    
    def _create_resource_attachment(self, region: str, resource_name: str, 
                                  emoji: str, resources: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Create attachment for a specific resource type."""
        fields = []
        
        for resource in resources[:10]:  # Limit to 10 resources per attachment
            resource_id = resource.get('resource_id', 'N/A')
            status = resource.get('status', 'unknown')
            reason = resource.get('reason', 'No reason provided')
            cost = resource.get('estimated_monthly_cost', 0)
            
            # Format resource details
            details = f"*{resource_id}*\n"
            details += f"Status: {status.title()}\n"
            details += f"Reason: {reason}\n"
            if cost > 0:
                details += f"Monthly Cost: ${cost:.2f}\n"
            
            # Add tags if available
            tags = resource.get('tags', {})
            if tags:
                tag_str = ", ".join([f"{k}={v}" for k, v in list(tags.items())[:3]])
                if len(tags) > 3:
                    tag_str += "..."
                details += f"Tags: {tag_str}"
            
            fields.append({
                "title": f"{emoji} {resource_name}",
                "value": details,
                "short": True
            })
        
        # Determine color based on resource status
        has_unused = any(r.get('status') == 'unused' for r in resources)
        color = "danger" if has_unused else "warning"
        
        return {
            "color": color,
            "title": f"{resource_name} in {region}",
            "fields": fields,
            "mrkdwn_in": ["text", "fields"]
        }
    
    def send_alert(self, findings: Dict[str, Any]) -> bool:
        """
        Send alert to Slack.
        
        Args:
            findings: Dictionary containing scan findings
            
        Returns:
            True if alert was sent successfully, False otherwise
        """
        if not self._is_configured():
            self.logger.warning("Slack webhook URL not configured. Skipping notification.")
            return False
        
        try:
            message = self._format_slack_message(findings)
            
            response = requests.post(
                self.webhook_url,
                json=message,
                headers={'Content-Type': 'application/json'},
                timeout=30
            )
            
            response.raise_for_status()
            
            self.logger.info("Slack notification sent successfully")
            return True
            
        except requests.exceptions.RequestException as e:
            self.logger.error(f"Failed to send Slack notification: {str(e)}")
            return False
        except Exception as e:
            self.logger.error(f"Unexpected error sending Slack notification: {str(e)}")
            return False
    
    def send_custom_message(self, text: str, color: str = "good") -> bool:
        """
        Send a custom message to Slack.
        
        Args:
            text: Message text
            color: Attachment color (good, warning, danger)
            
        Returns:
            True if message was sent successfully, False otherwise
        """
        if not self._is_configured():
            self.logger.warning("Slack webhook URL not configured. Skipping notification.")
            return False
        
        try:
            message = {
                "channel": self.channel,
                "username": self.username,
                "icon_emoji": self.icon_emoji,
                "attachments": [
                    {
                        "color": color,
                        "text": text,
                        "mrkdwn_in": ["text"],
                        "footer": "AWS Resource Usage Tracker",
                        "ts": datetime.now().timestamp()
                    }
                ]
            }
            
            response = requests.post(
                self.webhook_url,
                json=message,
                headers={'Content-Type': 'application/json'},
                timeout=30
            )
            
            response.raise_for_status()
            
            self.logger.info("Custom Slack message sent successfully")
            return True
            
        except requests.exceptions.RequestException as e:
            self.logger.error(f"Failed to send custom Slack message: {str(e)}")
            return False
        except Exception as e:
            self.logger.error(f"Unexpected error sending custom Slack message: {str(e)}")
            return False
    
    def test_connection(self) -> bool:
        """Test Slack webhook connection."""
        if not self._is_configured():
            self.logger.warning("Slack webhook URL not configured.")
            return False
        
        try:
            test_message = {
                "channel": self.channel,
                "username": self.username,
                "icon_emoji": self.icon_emoji,
                "text": "AWS Resource Usage Tracker - Connection Test",
                "attachments": [
                    {
                        "color": "good",
                        "text": "Successfully connected to Slack!",
                        "footer": "AWS Resource Usage Tracker",
                        "ts": datetime.now().timestamp()
                    }
                ]
            }
            
            response = requests.post(
                self.webhook_url,
                json=test_message,
                headers={'Content-Type': 'application/json'},
                timeout=30
            )
            
            response.raise_for_status()
            
            self.logger.info("Slack connection test successful")
            return True
            
        except requests.exceptions.RequestException as e:
            self.logger.error(f"Slack connection test failed: {str(e)}")
            return False
        except Exception as e:
            self.logger.error(f"Unexpected error during Slack connection test: {str(e)}")
            return False
