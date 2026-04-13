#!/usr/bin/env python3
"""
AWS Resource Usage Tracker - Main Entry Point
Identifies unused or underutilized AWS resources to optimize cloud costs.
"""

import os
import sys
import logging
import argparse
from datetime import datetime
from typing import Dict, List, Any

from ec2_checker import EC2Checker
from ebs_checker import EBSChecker
from eip_checker import EIPChecker
from slack_notifier import SlackNotifier
from cloudwatch_utils import CloudWatchUtils


class AWSResourceTracker:
    """Main tracker class that orchestrates all resource checks."""
    
    def __init__(self, regions: List[str] = None):
        self.regions = regions or [os.getenv('AWS_DEFAULT_REGION', 'us-east-1')]
        self.logger = self._setup_logging()
        self.slack_notifier = SlackNotifier()
        self.cloudwatch_utils = CloudWatchUtils()
        
        # Initialize checkers
        self.ec2_checker = EC2Checker(self.cloudwatch_utils)
        self.ebs_checker = EBSChecker()
        self.eip_checker = EIPChecker()
        
    def _setup_logging(self) -> logging.Logger:
        """Setup logging configuration."""
        log_level = os.getenv('LOG_LEVEL', 'INFO')
        logging.basicConfig(
            level=getattr(logging, log_level),
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('aws_resource_tracker.log'),
                logging.StreamHandler(sys.stdout)
            ]
        )
        return logging.getLogger(__name__)
    
    def scan_all_resources(self) -> Dict[str, Any]:
        """Scan all AWS resources across specified regions."""
        self.logger.info(f"Starting AWS resource scan for regions: {self.regions}")
        
        all_findings = {
            'timestamp': datetime.utcnow().isoformat(),
            'regions': {},
            'summary': {
                'unused': 0,
                'underutilized': 0,
                'active': 0,
                'total_cost_savings': 0.0
            }
        }
        
        for region in self.regions:
            self.logger.info(f"Scanning region: {region}")
            region_findings = {
                'ec2_instances': [],
                'ebs_volumes': [],
                'elastic_ips': []
            }
            
            try:
                # Check EC2 instances
                ec2_results = self.ec2_checker.check_instances(region)
                region_findings['ec2_instances'] = ec2_results
                
                # Check EBS volumes
                ebs_results = self.ebs_checker.check_volumes(region)
                region_findings['ebs_volumes'] = ebs_results
                
                # Check Elastic IPs
                eip_results = self.eip_checker.check_elastic_ips(region)
                region_findings['elastic_ips'] = eip_results
                
                # Update summary
                for resource_type in ['ec2_instances', 'ebs_volumes', 'elastic_ips']:
                    for resource in region_findings[resource_type]:
                        status = resource.get('status', 'active')
                        all_findings['summary'][status] += 1
                        if resource.get('estimated_monthly_cost'):
                            all_findings['summary']['total_cost_savings'] += resource['estimated_monthly_cost']
                
                all_findings['regions'][region] = region_findings
                
            except Exception as e:
                self.logger.error(f"Error scanning region {region}: {str(e)}")
                all_findings['regions'][region] = {'error': str(e)}
        
        return all_findings
    
    def generate_report(self, findings: Dict[str, Any], format_type: str = 'json') -> str:
        """Generate report in specified format."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        if format_type.lower() == 'csv':
            return self._generate_csv_report(findings, timestamp)
        else:
            return self._generate_json_report(findings, timestamp)
    
    def _generate_csv_report(self, findings: Dict[str, Any], timestamp: str) -> str:
        """Generate CSV report."""
        import csv
        import io
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Header
        writer.writerow([
            'Region', 'Resource Type', 'Resource ID', 'Status', 
            'Reason', 'Estimated Monthly Cost ($)', 'Tags'
        ])
        
        # Data rows
        for region, region_data in findings['regions'].items():
            if 'error' in region_data:
                writer.writerow([region, 'ERROR', '', '', region_data['error'], '', ''])
                continue
                
            for resource_type in ['ec2_instances', 'ebs_volumes', 'elastic_ips']:
                for resource in region_data.get(resource_type, []):
                    writer.writerow([
                        region,
                        resource_type.replace('_', ' ').title(),
                        resource.get('resource_id', ''),
                        resource.get('status', ''),
                        resource.get('reason', ''),
                        resource.get('estimated_monthly_cost', 0),
                        str(resource.get('tags', {}))
                    ])
        
        filename = f'aws_resource_report_{timestamp}.csv'
        with open(filename, 'w') as f:
            f.write(output.getvalue())
        
        return filename
    
    def _generate_json_report(self, findings: Dict[str, Any], timestamp: str) -> str:
        """Generate JSON report."""
        import json
        
        filename = f'aws_resource_report_{timestamp}.json'
        with open(filename, 'w') as f:
            json.dump(findings, f, indent=2, default=str)
        
        return filename
    
    def send_alerts(self, findings: Dict[str, Any]) -> bool:
        """Send alerts to Slack for unused/underutilized resources."""
        try:
            return self.slack_notifier.send_alert(findings)
        except Exception as e:
            self.logger.error(f"Failed to send Slack alerts: {str(e)}")
            return False


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='AWS Resource Usage Tracker')
    parser.add_argument('--regions', nargs='+', help='AWS regions to scan')
    parser.add_argument('--format', choices=['json', 'csv'], default='json', 
                       help='Report format')
    parser.add_argument('--no-slack', action='store_true', 
                       help='Skip Slack notifications')
    parser.add_argument('--output-dir', default='.', 
                       help='Output directory for reports')
    
    args = parser.parse_args()
    
    # Initialize tracker
    tracker = AWSResourceTracker(regions=args.regions)
    
    try:
        # Scan resources
        findings = tracker.scan_all_resources()
        
        # Generate report
        os.chdir(args.output_dir)
        report_file = tracker.generate_report(findings, args.format)
        print(f"Report generated: {report_file}")
        
        # Send alerts
        if not args.no_slack:
            alert_sent = tracker.send_alerts(findings)
            if alert_sent:
                print("Slack alerts sent successfully")
            else:
                print("Failed to send Slack alerts")
        
        # Print summary
        summary = findings['summary']
        print(f"\nScan Summary:")
        print(f"  Unused resources: {summary['unused']}")
        print(f"  Underutilized resources: {summary['underutilized']}")
        print(f"  Active resources: {summary['active']}")
        print(f"  Estimated monthly savings: ${summary['total_cost_savings']:.2f}")
        
    except Exception as e:
        tracker.logger.error(f"Main execution failed: {str(e)}")
        sys.exit(1)


if __name__ == '__main__':
    main()
